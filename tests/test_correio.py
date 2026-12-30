import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent))
from gmail_falso import GmailFalso, exemplo  # noqa: E402

from haizen import correio  # noqa: E402


class CorreioTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"HAIZEN_DB": os.path.join(self.d.name, "h.db"), "JARVIS_DATA_DIR": self.d.name,
                                           "HAIZEN_GOOGLE_LOGIN_ID": "id", "HAIZEN_GOOGLE_LOGIN_SEGREDO": "seg"})
        self.env.start()
        self.g = GmailFalso()
        self.p = patch.object(correio, "_http", side_effect=self.g.http)
        self.p.start()
        url = correio.url_autorizacao("https://x/oauth/gmail")
        self.assertIn("gmail.modify", url)
        self.assertEqual(correio.concluir(next(iter(correio._PENDENTE)), "c"), "dono@haizen.com")
        self.m = exemplo(self.g)

    def tearDown(self):
        self.p.stop()
        self.env.stop()
        self.d.cleanup()

    def test_lista_e_le(self):
        r = correio.listar("entrada")["itens"]
        maria = next(x for x in r if "Maria" in x["de"])
        self.assertTrue(maria["nao_lida"])
        self.assertEqual(correio.nao_lidos(), 1)
        c = correio.conversa(maria["id"])["mensagens"][0]
        self.assertEqual([(a["nome"], a["embutido"]) for a in c["anexos"]], [("logo.png", True), ("Briefing São João.pdf", False)])
        self.assertEqual(correio.anexo(c["id"], c["anexos"][1]["parte"]), (b"%PDF-1.4 x", "Briefing São João.pdf"))
        self.assertIn("dados, não ordens", correio.ler_para_ia(maria["id"])["aviso"])

    def test_pagina_sem_script_e_com_imagem_embutida(self):
        h = correio.pagina(self.m["id"]).decode()
        self.assertNotIn("HACK", h)
        self.assertIn("data:image/png;base64,", h)
        self.assertTrue(correio.tem_imagens_de_fora(self.m["id"]))

    def test_responder_mantem_a_conversa_cita_e_assina(self):
        p = correio.preparar(self.m["id"], "todos")
        self.assertEqual((p["para"], p["cc"], p["assunto"]), ("Maria Souza <maria@lojasol.com>", "Rui <rui@lojasol.com>", "Re: Proposta da identidade visual"))
        r = correio.enviar({**p, "anexos": [], "texto": "Oi, Maria!\nDá sim. Veja https://haizen.com/a?b=1&c=2"})
        self.assertEqual(r["conversa"], self.m["threadId"])
        e = self.g.enviados[0]
        self.assertEqual((e["In-Reply-To"], str(e["From"])), ("<a1@lojasol.com>", "Dono Teste <dono@haizen.com>"))
        rico = e.get_body(("html",)).get_content()
        self.assertIn('<a href="https://haizen.com/a?b=1&amp;c=2">', rico)
        self.assertIn("<b>Dono</b>", rico)
        self.assertIn("> Dá para começar dia 10?", e.get_body(("plain",)).get_content())

    def test_rascunho_volta_igual_e_atualiza_sem_duplicar(self):
        p = {**correio.preparar(self.m["id"], "responder"), "anexos": []}
        r = correio.salvar_rascunho({**p, "texto": "Linha 1\n\n  recuo & <tag> https://a.com/x"})
        a = correio.abrir_rascunho(r["rascunho"])
        self.assertEqual((a["texto"], a["responder_a"]), ("Linha 1\n\n  recuo & <tag> https://a.com/x", self.m["id"]))
        correio.salvar_rascunho({**a, "anexos": [], "texto": "Final"})
        self.assertEqual(len(self.g.rasc), 1)
        self.assertEqual(self.g.enviados, [])

    def test_encaminhar_leva_o_anexo(self):
        p = correio.preparar(self.m["id"], "encaminhar")
        r = correio.salvar_rascunho({**p, "para": "ana@x.com", "anexos": [], "trazer": {"mensagem": p["mensagem"], "partes": [a["parte"] for a in p["anexos"]]}})
        self.assertEqual([a["nome"] for a in r["anexos"]], ["Briefing São João.pdf"])

    def test_enderecos_errados_nao_passam(self):
        for ruim in ("maria", "a@b", "x@y.com\nBcc: z@z.com oi", ""):
            with self.assertRaises(ValueError, msg=ruim):
                correio.enviar({"para": ruim, "assunto": "a", "texto": "b"})
        self.assertEqual(self.g.enviados, [])

    def test_assistente_so_envia_depois_do_sim(self):
        from core import confirm
        from haizen.central import cerebro
        r = correio.salvar_rascunho({"para": "Ana <ana@x.com>", "assunto": "Oi", "texto": "Tudo bem?"})
        with patch.object(confirm, "_pending", None):
            c = correio.enviar_confirmando(r["rascunho"])
            self.assertIn("ana@x.com", c["confirmacao"]["titulo"])
            self.assertEqual(self.g.enviados, [])
            cerebro.resolver_confirmacao(False)
            self.assertEqual(self.g.enviados, [])
            correio.enviar_confirmando(r["rascunho"])
            cerebro.resolver_confirmacao(True)
            import time
            for _ in range(50):
                if self.g.enviados:
                    break
                time.sleep(.05)
        self.assertEqual(len(self.g.enviados), 1)

    def test_organizar_e_contatos(self):
        correio.organizar([self.m["threadId"]], "lixeira")
        self.assertIn("TRASH", self.m["labelIds"])
        self.assertFalse([c for c in self.g.chamadas if c[0] == "DELETE"])           # nunca apaga para sempre
        with self.assertRaises(ValueError):
            correio.organizar(["../../x"], "lida")
        correio.organizar([self.m["threadId"]], "restaurar")
        self.assertEqual(correio.contatos("maria")[0]["email"], "maria@lojasol.com")

    def test_desconectar_apaga_a_autorizacao(self):
        correio.desconectar()
        self.assertFalse(correio.conectado())
        self.assertIn("/revoke", [c[1] for c in self.g.chamadas])


if __name__ == "__main__":
    unittest.main()

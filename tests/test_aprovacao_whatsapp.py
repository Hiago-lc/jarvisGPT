import os
import tempfile
import unittest
from unittest import mock


class AprovacaoWhatsAppTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"JARVIS_DATA_DIR": self.tmp.name}); self.env.start()
        from haizen import aprovacao_whatsapp as A, store
        self.A, self.store = A, store

    def tearDown(self):
        self.env.stop(); self.tmp.cleanup()

    def test_interpretar(self):
        f = self.A.interpretar
        self.assertEqual(f("aprovar 12", 0, [12, 13]), ("aprovar", 12, ""))
        self.assertEqual(f("Ajustar 13: logo maior e fundo escuro", 0, [12, 13]), ("ajustar", 13, "logo maior e fundo escuro"))
        self.assertEqual(f("aprovado", 0, [12]), ("aprovar", 12, ""))          # só uma pendente
        self.assertIsNone(f("aprovado", 0, [12, 13]))                           # ambíguo: não chuta
        self.assertEqual(f("aprovar", 13, [12, 13]), ("aprovar", 13, ""))      # a última avisada
        self.assertIsNone(f("ajustar 12", 0, [12]))                             # ajuste sem texto
        self.assertIsNone(f("aprovar 99", 0, [12]))                             # não está pendente
        self.assertIsNone(f("📦 Atlas · entrega pronta (nº 12) aprovar 12", 0, [12]))   # mensagem do próprio Atlas
        self.assertIsNone(f("bom dia, tudo certo?", 0, [12]))

    def test_processa_uma_vez(self):
        s = self.store
        t = s.criar_trabalho("designer", "banner", "claude", None, titulo="Banner")
        s.atualizar(t["id"], status="aguardando_aprovacao")
        msgs = [{"id": "m1", "de": "contato", "tipo": "texto", "texto": f"aprovar {t['id']}"}]
        with mock.patch.object(self.A, "_enviar", return_value=True), \
                mock.patch("haizen.servicos.aprovar", return_value={}) as ap:
            self.assertEqual(self.A.processar(msgs), [f"aprovar {t['id']}"])
            self.assertEqual(self.A.processar(msgs), [])                         # a mesma mensagem não repete
        ap.assert_called_once_with(t["id"], "")

    def test_mensagem_tem_link_e_instrucoes(self):
        s = self.store
        t = s.criar_trabalho("video", "reels", "claude", None, titulo="Reels KHOTZ")
        with mock.patch.dict(os.environ, {"HAIZEN_URL_PUBLICA": "https://atlasbyhaizen.tech"}):
            m = self.A.mensagem(t)
        self.assertIn(f"https://atlasbyhaizen.tech/#/agentes/{t['id']}", m)
        self.assertIn(f"aprovar {t['id']}", m)


if __name__ == "__main__":
    unittest.main()

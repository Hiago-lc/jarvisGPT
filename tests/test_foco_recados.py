"""Busca de referências no assunto do pedido e recados do dono no meio do trabalho."""
import html
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from haizen import recados
from haizen.producao import foco, visual


class FocoTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.p = Path(self.d.name)

    def tearDown(self):
        self.d.cleanup()

    def test_ocasiao(self):
        for t, v in {"Criativo de Natal para a loja": ["natal"], "posts de réveillon e natal": ["ano novo", "natal"], "arte dia das mães": ["dia das mães"],
                     "pacote de viagem para Natal/RN": [], "excursão com hotel em Natal": [], "promoção de Natal: pacotes para Porto Seguro": ["natal"],
                     "camisa polo por R$ 197": [], "Feliz Natal da pousada em Natal": ["natal"]}.items():
            self.assertEqual(foco.ocasioes(t), v, t)

    def test_busca_em_ingles_ou_comprida_volta_com_exemplo(self):
        foco.preparar("criativo de natal loja masculina", self.p)
        for t in ("menswear summer sale instagram ad layout", "um dois tres quatro cinco seis sete oito"):
            tema, aviso = foco.focar(t, self.p)
            self.assertEqual(tema, "")
            self.assertIn("criativo de natal", aviso)

    def test_ocasiao_entra_na_busca_e_tem_limite(self):
        self.assertIn("NATAL".lower(), foco.preparar("criativo de natal", self.p))
        self.assertEqual(foco.focar("criativo loja masculina", self.p)[0], "criativo loja masculina natal")
        self.assertEqual(foco.focar("criativo de natal", self.p), ("criativo de natal", ""))
        foco.focar("post natal", self.p), foco.focar("arte natal", self.p)
        self.assertEqual(foco.focar("criativo natal polo", self.p)[0], "")
        self.assertEqual(foco.focar("criativo natal polo", self.p, livre=True)[0], "criativo natal polo")

    def test_ordenar_tira_lixo_e_poe_o_tema_na_frente(self):
        pins = [{"titulo": x} for x in ("Summer bundle", "ပိုလို", "Loja de roupas", "Artesanato de natal", "Criativo Natal loja", "Post natalino", "a", "b", "c")]
        r = [p["titulo"] for p in foco.ordenar(pins, "criativo de natal loja")]
        self.assertEqual(r[0], "Criativo Natal loja")
        self.assertFalse({"Summer bundle", "ပိုလို", "Artesanato de natal"} & set(r))
        self.assertEqual(len(foco.ordenar([{"titulo": "bundle"}] * 3, "natal")), 3)      # nunca fica sem nada

    def test_grade_junta_sites_de_design(self):
        from PIL import Image
        def item(img, pag, t):
            return f'<a m="{html.escape(json.dumps({"murl": img, "purl": pag, "t": t}))}">'
        pag = item("https://x/1.jpg", "https://www.behance.net/gallery/1", "Natal") + item("https://x/2.jpg", "https://outro.com/behance.net", "Natal")
        self.assertEqual([p["orig"] for p in visual.pins_do_html_de_busca(pag, 9, "behance.net")], ["https://x/1.jpg"])
        f = self.p / "i.jpg"
        Image.new("RGB", (400, 500)).save(f)

        class R:
            def __enter__(s): return s
            def __exit__(s, *a): return False
            def read(s, *a): return f.read_bytes()
        with patch.object(visual, "_pins_api", return_value=[{"url": f"https://p/{i}", "titulo": "Natal"} for i in range(40)]), \
                patch.object(visual, "_do_site", side_effect=[[{"url": "https://b/1", "titulo": "Natal", "fonte": "behance"}], RuntimeError("fora")]), \
                patch.object(visual, "_arq_vistos", return_value=None), patch.object(visual.urllib.request, "urlopen", return_value=R()):
            r = visual._pinterest("criativo de natal", self.p, sites=("behance.net", "designi.com.br"))
        self.assertEqual([p.get("fonte") for p in r["pins"]].count("behance"), 1)
        self.assertGreaterEqual(len(r["pins"]), 13)


class RecadosTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.p = Path(self.d.name)
        self.t = {"id": 5, "agente": "criativos", "status": "executando", "executor": "claude", "pasta": str(self.p / "t"), "cliente_id": 1, "pedido": "x"}
        self.ps = [patch("core.data_paths.data_dir", return_value=self.d.name), patch("haizen.store.trabalho", side_effect=lambda i: self.t),
                   patch("haizen.memoria.aprender_depois")]
        self.mem = [x.start() for x in self.ps][2]

    def tearDown(self):
        for x in self.ps:
            x.stop()
        self.d.cleanup()

    def _gancho(self, evento):
        cmd = json.loads(recados.configuracao(5, sys.executable).read_text())["hooks"][evento][0]["hooks"][0]["command"]
        r = subprocess.run(cmd, shell=True, input=json.dumps({"hook_event_name": evento}), capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        return json.loads(r.stdout) if r.stdout.strip() else None

    def test_entrega_uma_vez_so(self):
        self.assertIsNone(self._gancho("PostToolUse"))
        recados.enviar(5, "troca o fundo; preço maior ção")
        self.assertIsNone(recados.listar(5)[0].get("lido_em"))
        self.assertIn("preço maior ção", self._gancho("PostToolUse")["hookSpecificOutput"]["additionalContext"])
        self.assertIsNone(self._gancho("Stop"))
        self.assertTrue(recados.listar(5)[0]["lido_em"])
        recados.enviar(5, "outro")
        self.assertEqual(self._gancho("Stop")["decision"], "block")
        self.assertEqual([r["n"] for r in recados.listar(5)], [1, 2])
        self.assertEqual(self.mem.call_count, 2)

    def test_recusas(self):
        with self.assertRaises(ValueError):
            recados.enviar(5, "  ")
        for k, v in (("status", "aprovado"), ("agente", "gerente"), ("executor", "local")):
            velho, self.t[k] = self.t[k], v
            with self.assertRaises(ValueError):
                recados.enviar(5, "oi")
            self.t[k] = velho

    def test_print_vai_para_a_pasta(self):
        f = self.p / "ref.PNG"
        f.write_bytes(b"x")
        with patch("haizen.central.anexos.varios", return_value=[{"caminho": str(f)}]):
            r = recados.enviar(5, "", ["a"])
        self.assertTrue(Path(r["arquivos"][0]).is_file())
        self.assertIn(r["arquivos"][0], recados.texto([r]))

    def test_chegou_na_checagem_e_atendido_e_o_diretor_sabe(self):
        from haizen import executor
        recados.enviar(5, "sem bola de natal")
        self.assertIn("sem bola de natal", executor._recados_na_checagem(self.t))
        with patch.object(executor, "executar_producao", return_value={"result": "ok", "session_id": "s"}) as ex, patch.object(executor, "arrumar_entrega"):
            r = executor.atender_recados(self.t, self.p, {"result": "v1", "session_id": "s"}, "", lambda x: {**x, "conferido": 1})
            self.assertIn("sem bola de natal", ex.call_args[0][0])
            self.assertEqual(ex.call_args[1]["sessao"], "s")
            self.assertEqual(r["conferido"], 1)
            executor.atender_recados(self.t, self.p, r, "", lambda x: x)
            self.assertEqual(ex.call_count, 1)

    def test_gancho_so_com_trabalho_rodando(self):
        from haizen import executor
        with patch.dict(executor._EM_EXECUCAO, {"tid": None}):
            self.assertEqual(executor._ganchos(self.p), [])
        with patch.dict(executor._EM_EXECUCAO, {"tid": 5}):
            self.assertEqual(executor._ganchos(self.p)[0], "--settings")
            with patch.dict(os.environ, {"HAIZEN_RECADOS": "0"}):
                self.assertEqual(executor._ganchos(self.p), [])


if __name__ == "__main__":
    unittest.main()

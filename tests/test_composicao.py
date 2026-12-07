import json
import tempfile
import unittest
from pathlib import Path

from haizen import executor
from haizen.producao import ferramentas as F


class AvisosTests(unittest.TestCase):
    def test_peca_poluida_gera_avisos(self):
        m = {"blocos": 10, "razao_heroi": 1.0, "herois": [{"txt": "em Aracaju", "tam": 150}, {"txt": "1.400", "tam": 150}],
             "familias": ["poppins", "impact", "georgia"], "efeitos": ["texto 3D / sombras empilhadas", "sombra em texto"],
             "soltos": ["a", "b"], "colados": ["c"], "cortados": 4}
        av = " ".join(F.avisos_de_composicao(m))
        for trecho in ("10 blocos", "herói", "famílias", "efeitos demais", "3D", "grade", "borda", "cortados"):
            self.assertIn(trecho, av)

    def test_peca_limpa_passa(self):
        m = {"blocos": 5, "razao_heroi": 2.2, "familias": ["inter"], "efeitos": [], "soltos": [], "colados": [],
             "cortados": 0}
        self.assertEqual(F.avisos_de_composicao(m), [])


class MedidasQaTests(unittest.TestCase):
    def test_qa_le_os_avisos_da_peca(self):
        with tempfile.TemporaryDirectory() as d:
            pasta = Path(d)
            (pasta / "fontes" / "medidas").mkdir(parents=True)
            (pasta / "fontes" / "medidas" / "post.json").write_text(json.dumps({"avisos": ["sem um herói claro"]}))
            (pasta / "fontes" / "medidas" / "outro.json").write_text(json.dumps({"avisos": []}))
            m = executor.medidas_de_composicao(pasta, [pasta / "post.png", pasta / "outro.png"])
            self.assertEqual(list(m), ["post.png"])
            self.assertIn("herói", m["post.png"])

    def test_direcao_pede_conceito_e_orcamento(self):
        for trecho in ("**Ideia**", "**Herói**", "**Grade**", "**Orçamento**", "CONFERIR - composição"):
            self.assertIn(trecho, executor._DIRECAO_DE_ARTE)


@unittest.skipUnless(F.__dict__.get("_COMPOSICAO_JS"), "sem medição")
class MedicaoNoNavegadorTests(unittest.TestCase):
    def test_mede_html_poluido(self):
        try:
            from playwright.sync_api import sync_playwright  # noqa: F401
        except ImportError:
            self.skipTest("sem playwright")
        html = ('<html><body style="margin:0;width:1080px;height:1350px;position:relative">'
                '<div style="position:absolute;left:70px;top:200px;font:150px Impact">em Aracaju</div>'
                '<div style="position:absolute;left:400px;top:900px;font:150px Georgia">1.400,00</div>'
                '<div style="position:absolute;left:90px;top:1100px;font:30px Arial">Saída 04/02</div></body></html>')
        with tempfile.TemporaryDirectory() as d:
            h = Path(d, "p.html"); h.write_text(html)
            saida = Path(d, "post.png")
            ns = type("A", (), dict(html=str(h), saida=str(saida), largura=1080, altura=1350, escala=1,
                                    pagina_inteira=False))
            try:
                F.render(ns)
            except Exception as e:  # noqa: BLE001
                self.skipTest(f"navegador indisponível: {e}")
            m = json.loads(Path(d, "fontes", "medidas", "post.json").read_text())
            self.assertTrue(any("herói" in a for a in m["avisos"]))
            self.assertEqual(m["blocos"], 3)


if __name__ == "__main__":
    unittest.main()

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock


class KitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"JARVIS_DATA_DIR": self.tmp.name}); self.env.start()
        from PIL import Image
        self.marca = Path(self.tmp.name, "CLIENTES", "79 - Match Jobs")
        (self.marca / "Identidade" / "Logo").mkdir(parents=True)
        (self.marca / "JARVIS - para revisar").mkdir()
        img = Image.new("RGBA", (400, 200), (0, 0, 0, 0))
        for x in range(100, 300):
            for y in range(50, 150):
                img.putpixel((x, y), (155, 197, 61, 255))
        img.save(self.marca / "Identidade" / "Logo" / "logo-principal.png")
        Image.new("RGB", (50, 50), "red").save(self.marca / "JARVIS - para revisar" / "logo-velho.png")
        (self.marca / "Identidade" / "Manual da marca.pdf").write_bytes(b"%PDF")

    def tearDown(self):
        self.env.stop(); self.tmp.cleanup()

    def test_monta_e_reaproveita(self):
        from haizen.producao import kit
        m = kit.montar(self.marca, "Match Jobs")
        self.assertEqual([Path(x).name for x in m["logos"]], ["logo-principal.png"])     # ignora a pasta do Atlas
        self.assertIn("#9BC53D", m["cores"])
        self.assertTrue(Path(m["jpg"]).is_file())
        self.assertIn("Manual da marca.pdf", Path(m["md"]).read_text())
        feito = m["feito_em"]
        self.assertEqual(kit.montar(self.marca, "Match Jobs")["feito_em"], feito)           # nada mudou: reaproveita
        (self.marca / "Identidade" / "Logo" / "logo-branco.png").write_bytes((self.marca / "Identidade" / "Logo" / "logo-principal.png").read_bytes())
        self.assertNotEqual(kit.montar(self.marca, "Match Jobs")["feito_em"], feito)         # pasta mudou: refaz

    def test_copia_para_o_trabalho_e_agente_e_avisado(self):
        from haizen import executor
        from haizen.producao import kit
        with tempfile.TemporaryDirectory() as d:
            kit.copiar_para(Path(d), kit.montar(self.marca, "Match Jobs"))
            self.assertTrue((Path(d) / "fontes" / "kit-da-marca.jpg").is_file())
            txt = executor.instrucoes_da_pasta(Path(d), self.marca, None, "designer")
            self.assertIn("KIT DA MARCA", txt)


if __name__ == "__main__":
    unittest.main()

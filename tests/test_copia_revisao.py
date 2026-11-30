import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from haizen import executor


class CopiaRevisaoTests(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.orig, self.dest = self.d / "v6", self.d / "v7"
        tema = self.orig / "fontes/atual/app/public/wp-content/themes/hello"
        (tema / "vendor/elementor").mkdir(parents=True)
        (tema / "vendor/elementor/x.php").write_text("x")
        (tema / "style.css").write_text("css")
        (self.orig / "node_modules/pkg").mkdir(parents=True)
        (self.orig / "node_modules/pkg/i.js").write_text("x")
        (self.orig / "RELATORIO.md").write_text("rel")
        (self.orig / "01 - Peça.png").write_bytes(b"png")
        self.dest.mkdir()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def test_pula_dependencias_e_lista_o_que_ficou_de_fora(self):
        fora = executor._copiar_versao_anterior(self.orig, self.dest)
        self.assertTrue((self.dest / "01 - Peça.png").is_file())
        self.assertTrue((self.dest / "fontes/RELATORIO-versao-anterior.md").is_file())
        self.assertTrue((self.dest / "fontes/atual/app/public/wp-content/themes/hello/style.css").is_file())
        self.assertFalse((self.dest / "node_modules").exists())
        self.assertFalse(list(self.dest.rglob("vendor")))
        nomes = {p.name for p in fora}
        self.assertIn("vendor", nomes)
        self.assertIn("node_modules", nomes)

    def test_erro_do_drive_nao_derruba_o_trabalho(self):
        real = Path.mkdir

        def falha(self, *a, **k):
            if "hello" in self.as_posix():
                raise OSError(5, "Input/output error")
            return real(self, *a, **k)
        with patch.object(Path, "mkdir", falha):
            fora = executor._copiar_versao_anterior(self.orig, self.dest)
        self.assertTrue((self.dest / "01 - Peça.png").is_file())
        self.assertTrue(any("hello" in p.as_posix() for p in fora))

    def test_limite_de_arquivos(self):
        for i in range(5):
            (self.orig / f"f{i}.txt").write_text("x")
        with patch.object(executor, "MAX_ARQUIVOS_COPIA", 3):
            fora = executor._copiar_versao_anterior(self.orig, self.dest)
        self.assertEqual(len([f for f in self.dest.rglob("*") if f.is_file()]), 3)
        self.assertTrue(fora)


if __name__ == "__main__":
    unittest.main()

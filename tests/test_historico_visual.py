import os
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from haizen import executor


def _img(p: Path, cor):
    p.parent.mkdir(parents=True, exist_ok=True)
    # ruído para passar de 60 KB (arquivo de peça de verdade)
    im = Image.effect_noise((500, 625), 80).convert("RGB")
    im.paste(Image.new("RGB", (200, 200), cor), (0, 0))
    im.save(p, quality=95)


class HistoricoVisualTests(unittest.TestCase):
    def test_grade_com_pecas_recentes_sem_as_do_jarvis(self):
        with tempfile.TemporaryDirectory() as d:
            marca = Path(d) / "28 - Stylle Turismo"
            for i, pasta in enumerate(("33 - Natal Porto Seguro", "36 - Criativos novos", "01 - Vaquejada")):
                for j in range(4):
                    _img(marca / pasta / f"peca{j}.jpg", (i * 80, j * 50, 120))
            _img(marca / "JARVIS - para revisar" / "x" / "ruim.jpg", (255, 0, 0))
            trabalho = Path(d) / "trab"
            g = executor.historico_visual(marca, trabalho)
            self.assertIsNotNone(g)
            lista = g.with_suffix(".txt").read_text(encoding="utf-8").splitlines()
            self.assertNotIn("JARVIS", " ".join(lista))
            self.assertEqual(sum("36 - Criativos novos" in x for x in lista), 3)       # até 3 por pasta
            self.assertTrue(lista[0].split("/")[-2].startswith("36"))                  # mais nova primeiro
            md = executor.instrucoes_da_pasta(trabalho, marca, None, "criativos")
            self.assertIn("Peças antigas do cliente", md)

    def test_cliente_sem_pecas_nao_gera(self):
        with tempfile.TemporaryDirectory() as d:
            marca = Path(d) / "cli"
            marca.mkdir()
            self.assertIsNone(executor.historico_visual(marca, Path(d) / "t"))


if __name__ == "__main__":
    unittest.main()

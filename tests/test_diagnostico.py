import tempfile
import unittest
from pathlib import Path
from unittest import mock

from haizen import diagnostico
from haizen.producao import hyperframes


class DiagnosticoTests(unittest.TestCase):
    def test_render_de_teste_fica_fora_dos_projetos_e_e_apagado(self):
        usadas = []

        def criar(nome, formato):
            p = hyperframes.trabalhos() / nome
            p.mkdir(parents=True)
            usadas.append(p)
            return p

        def render(proj, saida, qualidade, fps):
            saida.write_bytes(b"0" * 4096)
            return saida

        original = hyperframes.trabalhos
        with mock.patch.object(hyperframes, "pronto", return_value=True), \
                mock.patch.object(hyperframes, "criar_projeto", side_effect=criar), \
                mock.patch.object(hyperframes, "render", side_effect=render):
            self.assertTrue(diagnostico.motion())
        self.assertIs(hyperframes.trabalhos, original)
        self.assertTrue(usadas and "atlas-diag-" in str(usadas[0]))
        self.assertFalse(usadas[0].exists())

    def test_drive_sem_montagem_falha_sem_quebrar(self):
        with mock.patch.dict("os.environ", {"HAIZEN_RAIZ_DRIVE": "/nao/existe"}):
            self.assertFalse(diagnostico.drive())


if __name__ == "__main__":
    unittest.main()

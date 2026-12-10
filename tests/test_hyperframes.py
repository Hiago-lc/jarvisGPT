import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from haizen import executor, skills
from haizen.producao import decupagem, hyperframes as hf


class HyperframesTests(unittest.TestCase):
    def test_projeto_fora_da_pasta_recusado(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"HAIZEN_HYPERFRAMES_DIR": d}):
            with self.assertRaises(ValueError):
                hf.projeto("/etc")

    def test_sem_instalacao_da_erro_claro(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"HAIZEN_HYPERFRAMES_DIR": d}), \
                mock.patch("shutil.which", return_value=None):
            self.assertFalse(hf.pronto())
            with self.assertRaisesRegex(RuntimeError, "sudo jarvis skills"):
                hf.criar_projeto("x")

    def test_resumo_do_check_ignora_log_depois_do_json(self):
        saida = ('{"ok": false, "layout": {"errorCount": 1, "warningCount": 0, "findings": [{"severity": "error", '
                 '"code": "overflow", "selector": "#t", "time": 2, "message": "texto vaza", "fixHint": "reduza"}]}, '
                 '"craft": {"errorCount": 0, "warningCount": 1, "findings": [{"severity": "warning", "code": '
                 '"dead_stretch", "message": "3 s parados"}]}}\n[hyperframes] check: report saved')
        r = hf._resumo_check(saida)
        self.assertIn("overflow #t 2: texto vaza → reduza", r)
        self.assertIn("dead_stretch", r)

    def test_copia_assets(self):
        with tempfile.TemporaryDirectory() as d:
            proj = Path(d)
            (proj / "logo final.png").write_bytes(b"x")
            self.assertEqual(hf.copiar_arquivos(proj, [proj / "logo final.png", proj / "nao-existe.png"]),
                             ["assets/logo-final.png"])

    def test_agente_nao_pode_compartilhar(self):
        self.assertIn("Bash(npx hyperframes share:*)", executor.BLOQUEADOS)
        self.assertIn("Bash(npx -y hyperframes publish:*)", executor.BLOQUEADOS)

    def test_skills_novas_chegam_em_quem_ja_salvou(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(skills, "_arq_config", return_value=Path(d, "s.json")):
            Path(d, "s.json").write_text('{"video": ["remotion-best-practices"]}')
            v = skills.config()["video"]
            self.assertIn("hyperframes", v)
            self.assertIn("gsap-plugins", v)
            skills.definir("video", ["remotion-best-practices"])   # escolha feita já conhecendo o catálogo novo
            self.assertEqual(skills.config()["video"], ["remotion-best-practices"])

    def test_prompt_tem_repertorio_de_marca(self):
        for trecho in ("A LOGO É CONSTRUÍDA", "PROIBIDO", "decupar_referencia", "hyperframes_quadros"):
            self.assertIn(trecho, executor._DIRECAO_DE_ARTE)


class DecupagemTests(unittest.TestCase):
    def test_acha_cenas_em_fusoes(self):
        try:
            from haizen.producao.ferramentas import ffmpeg
            ff = ffmpeg()
        except SystemExit:
            self.skipTest("sem ffmpeg")
        with tempfile.TemporaryDirectory() as d:
            v = Path(d, "v.mp4")
            # 3 cenas de cor com fusão de 0,6 s entre elas (sem corte seco)
            subprocess.run([ff, "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=white:s=320x180:d=3",
                            "-f", "lavfi", "-i", "color=c=0x2a1a6a:s=320x180:d=3",
                            "-f", "lavfi", "-i", "color=c=0xe86a10:s=320x180:d=3", "-filter_complex",
                            "[0][1]xfade=fade:duration=0.6:offset=2.4[a];[a][2]xfade=fade:duration=0.6:offset=4.8",
                            str(v)], check=True)
            txt = decupagem.decupar(v, Path(d, "p.jpg"))
            self.assertIn("3 cenas", txt)
            self.assertTrue(Path(d, "p.jpg").is_file())


if __name__ == "__main__":
    unittest.main()

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from haizen.producao import remotion


class RemotionTests(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.env = patch.dict(os.environ, {"HAIZEN_REMOTION_DIR": str(self.d)})
        self.env.start()
        b = self.d / "base"
        (b / "src").mkdir(parents=True)
        (b / "node_modules" / "remotion").mkdir(parents=True)
        (b / "package.json").write_text("{}")
        (b / "src" / "Root.tsx").write_text("x")

    def tearDown(self):
        self.env.stop()

    def test_projeto_leve_com_node_modules_da_base(self):
        p = remotion.criar_projeto("0042 - Natal/Stylle")
        self.assertTrue((p / "src" / "Root.tsx").is_file())
        self.assertTrue((p / "node_modules").is_symlink())
        self.assertEqual(remotion.projeto(str(p)), p.resolve())
        with self.assertRaises(ValueError):
            remotion.projeto(str(self.d / "base"))

    def test_sem_base_avisa(self):
        import shutil
        shutil.rmtree(self.d / "base" / "node_modules")
        with self.assertRaises(RuntimeError):
            remotion.criar_projeto("x")

    def test_render_chama_o_remotion_com_a_composicao(self):
        p = remotion.criar_projeto("v")
        chamadas = []

        def rodar(cmd, **k):
            chamadas.append((cmd, k["cwd"]))
            return subprocess.CompletedProcess(cmd, 0, "ok", "")
        with patch.object(remotion.subprocess, "run", side_effect=rodar):
            remotion.render(p, "Reels", self.d / "out" / "motion.mp4")
        cmd, cwd = chamadas[0]
        self.assertEqual(cmd[1:4], ["remotion", "render", "Reels"])
        self.assertEqual(cwd, p)

    def test_erro_do_render_traz_o_motivo(self):
        p = remotion.criar_projeto("v2")
        with patch.object(remotion.subprocess, "run",
                          return_value=subprocess.CompletedProcess([], 1, "", "Composition Reels not found")):
            with self.assertRaises(RuntimeError) as e:
                remotion.render(p, "Reels", self.d / "o.mp4")
        self.assertIn("not found", str(e.exception))


if __name__ == "__main__":
    unittest.main()

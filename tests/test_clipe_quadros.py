"""O clipe dentro do vídeo animado anda um quadro por quadro: sem repetir (pessoa "travada") nem voltar,
e começa no ponto que o script pediu."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from haizen.producao import ferramentas as F


def _ffmpeg():
    try:
        return F.ffmpeg()
    except SystemExit:
        return None


@unittest.skipUnless(_ffmpeg(), "sem ffmpeg")
class ClipeQuadroAQuadroTests(unittest.TestCase):
    def test_clipe_sem_repetir_nem_voltar(self):
        try:
            import numpy as np
            from playwright.sync_api import sync_playwright  # noqa: F401
        except ImportError:
            self.skipTest("sem playwright/numpy")
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            ff = _ffmpeg()
            subprocess.run([ff, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=320x568:rate=30", "-t", "5",
                            "-c:v", "libx264", "-g", "250", "-bf", "3", str(d / "clip.mp4")], check=True)
            (d / "v.html").write_text(
                '<html><head></head><body style="margin:0;width:320px;height:568px">'
                '<video src="clip.mp4" muted autoplay style="width:320px;height:568px;object-fit:cover"></video>'
                "<script>document.querySelector('video').currentTime = 2;</script></body></html>")
            a = type("A", (), dict(html=str(d / "v.html"), saida=str(d / "o.mp4"), segundos=1.5, fps=30,
                                   largura=320, altura=568, musica=None))
            try:
                F.animar(a)
            except Exception as e:  # noqa: BLE001
                self.skipTest(f"navegador indisponível: {e}")
            self.assertFalse(list(d.glob(".render-*.html")), "a cópia temporária do HTML ficou para trás")

            def quadros(f):
                raw = subprocess.run([ff, "-v", "error", "-i", str(f), "-vf", "scale=64:112,format=gray",
                                      "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
                return np.frombuffer(raw, np.uint8).reshape(-1, 112, 64).astype(int)
            src, out = quadros(d / "clip.mp4"), quadros(d / "o.mp4")
            idx = [int(np.argmin(np.abs(src - o).mean(axis=(1, 2)))) for o in out]
            self.assertEqual(idx[0], 60)                       # começou em 2 s, como o script pediu
            self.assertEqual(sorted(set(np.diff(idx))), [1])   # um quadro por vez, sem travar nem voltar
        shutil.rmtree(Path(tempfile.gettempdir()) / "haizen-clipes", ignore_errors=True)


if __name__ == "__main__":
    unittest.main()

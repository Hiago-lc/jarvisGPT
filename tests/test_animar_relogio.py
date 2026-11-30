import shutil
import subprocess
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path

from haizen.producao import ferramentas as f

try:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as _p:
        _p.chromium.launch().close()
    TEM_NAVEGADOR = bool(shutil.which("ffmpeg"))
except Exception:  # noqa: BLE001
    TEM_NAVEGADOR = False

HTML = """<!doctype html><html><head><style>
html,body{margin:0;background:#000}
#q{position:absolute;inset:0;background:#fff;opacity:0}
#q.on{animation:entra 1000ms linear forwards}
@keyframes entra{from{opacity:0}to{opacity:1}}
</style></head><body><div id=q></div>
<script>setTimeout(()=>document.getElementById('q').classList.add('on'),1000);</script>
</body></html>"""


def _brilho(video: Path, segundo: float) -> float:
    r = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", f"{segundo}", "-i", str(video), "-frames:v", "1",
                        "-vf", "scale=1:1,format=gray", "-f", "rawvideo", "-"], capture_output=True, check=True)
    return r.stdout[0] / 255


@unittest.skipUnless(TEM_NAVEGADOR, "sem navegador/ffmpeg")
class AnimarRelogioTests(unittest.TestCase):
    def test_objeto_que_surge_por_script_anima_na_hora_certa(self):
        with tempfile.TemporaryDirectory() as d:
            html = Path(d) / "a.html"
            html.write_text(HTML, encoding="utf-8")
            out = Path(d) / "a.mp4"
            f.animar(Namespace(html=str(html), saida=str(out), segundos=2.4, fps=10, largura=64, altura=64,
                               musica=""))
            self.assertLess(_brilho(out, 0.5), 0.05)          # antes do script: invisível
            self.assertAlmostEqual(_brilho(out, 1.5), 0.5, delta=0.2)  # no meio da entrada
            self.assertGreater(_brilho(out, 2.3), 0.9)        # terminou


if __name__ == "__main__":
    unittest.main()

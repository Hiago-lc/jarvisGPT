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


CORTE = """<!doctype html><html><head><style>
body{margin:0;width:270px;height:480px;background:#222;overflow:hidden;font:bold 30px sans-serif;color:#fff}
.foto{position:absolute;inset:-10px;background:#456}
#cortado{position:absolute;left:150px;top:200px;white-space:nowrap}
#entra{position:absolute;top:300px;left:10px;animation:e 1s linear both}
@keyframes e{from{transform:translateX(-300px)}to{transform:none}}
.caixa{position:absolute;top:150px;left:10px;width:100px;height:35px;overflow:hidden}
#ok{position:absolute;top:340px;left:20px}
</style></head><body><div class=foto></div><div id=cortado>PROMOÇÃO DE NATAL</div><div id=entra>Entra</div>
<div class=caixa><span>Texto comprido demais</span></div><div id=ok>Ok</div></body></html>"""


@unittest.skipUnless(TEM_NAVEGADOR, "sem navegador/ffmpeg")
class ConferirCortesTests(unittest.TestCase):
    def test_aponta_so_os_parados_cortados(self):
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as d:
            html = Path(d) / "c.html"
            html.write_text(CORTE, encoding="utf-8")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                f.animar(Namespace(html=str(html), saida=str(Path(d) / "c.mp4"), segundos=2, fps=10,
                                   largura=270, altura=480, musica=""))
            saida = buf.getvalue()
        self.assertIn("CONFERIR", saida)
        self.assertIn("PROMOÇÃO DE NATAL", saida)
        self.assertIn("Texto comprido demais", saida)
        self.assertNotIn('"Entra"', saida)       # entrada pela borda é de propósito
        self.assertNotIn('"Ok"', saida)
        self.assertNotIn("foto", saida)


class LimparRecorteTests(unittest.TestCase):
    def test_tira_veu_e_ilhas(self):
        from PIL import Image, ImageDraw
        from haizen.producao.visual import limpar_recorte
        im = Image.new("RGBA", (200, 200), (0, 0, 0, 0))
        dr = ImageDraw.Draw(im)
        dr.ellipse((50, 50, 150, 150), fill=(200, 50, 50, 255))
        dr.rectangle((0, 0, 199, 199), outline=(255, 255, 255, 12), width=6)
        dr.rectangle((5, 175, 8, 178), fill=(255, 255, 255, 255))           # restinho solto
        dr.ellipse((90, 90, 110, 110), fill=(200, 50, 50, 60))               # miolo "meio transparente"
        dr.rectangle((150, 95, 170, 105), fill=(200, 50, 50, 255))           # alça grudada: fica
        a = limpar_recorte(im).getchannel("A")
        self.assertEqual(a.getpixel((2, 2)), 0)
        self.assertEqual(a.getpixel((6, 176)), 0)
        self.assertEqual(a.getpixel((100, 100)), 255)                         # o produto não fura
        self.assertEqual(a.getpixel((165, 100)), 255)
        self.assertEqual(a.getpixel((60, 100)), 255)                          # borda não é comida

    def test_furo_grande_de_verdade_fica(self):
        from PIL import Image, ImageDraw
        from haizen.producao.visual import limpar_recorte
        im = Image.new("RGBA", (200, 200), (0, 0, 0, 0))
        dr = ImageDraw.Draw(im)
        dr.ellipse((10, 10, 190, 190), fill=(0, 0, 0, 255))
        dr.ellipse((60, 60, 140, 140), fill=(0, 0, 0, 0))                    # alça de bolsa: buraco real
        a = limpar_recorte(im).getchannel("A")
        self.assertEqual(a.getpixel((100, 100)), 0)


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(TEM_NAVEGADOR, "sem navegador/ffmpeg")
class PdfA4Tests(unittest.TestCase):
    def test_documento_vira_a4_e_avisa_margem_grande(self):
        import contextlib
        import io
        import pypdf
        base = ("<!doctype html><html><head><meta charset='utf-8'><style>body{font:11pt Arial;margin:0%s}</style>"
                "</head><body><h1>Escopo</h1><p>" + "Texto do documento de exemplo. " * 30 + "</p></body></html>")
        with tempfile.TemporaryDirectory() as d:
            for nome, extra, deve_avisar in (("cheio", "", False), ("estreito", ";max-width:480px;padding:60px", True)):
                h = Path(d) / f"{nome}.html"
                h.write_text(base % extra, encoding="utf-8")
                out = Path(d) / f"{nome}.pdf"
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    f.render(Namespace(html=str(h), saida=str(out), largura=1240, altura=1754, escala=1,
                                       pagina_inteira=False))
                caixa = pypdf.PdfReader(out).pages[0].mediabox
                self.assertAlmostEqual(float(caixa.width), 595, delta=2)      # A4 de verdade
                self.assertEqual("CONFERIR" in buf.getvalue(), deve_avisar, nome)

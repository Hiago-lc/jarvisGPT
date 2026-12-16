import os
import tempfile
import time
import unittest
from pathlib import Path

from haizen.central import servidor

STATIC = Path(servidor.__file__).resolve().parent / "static"


class AtividadeTests(unittest.TestCase):
    def setUp(self):
        servidor._ATIVIDADE.clear()

    def _arq(self, base, rel, idade=0):
        f = Path(base, rel)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"x")
        t = time.time() - idade
        os.utime(f, (t, t))

    def test_deduz_do_arquivo_mais_novo(self):
        with tempfile.TemporaryDirectory() as d:
            self._arq(d, "fontes/referencias/a.jpg", 30)
            self._arq(d, "fontes/peca.html", 10)
            self.assertEqual(servidor.atividade({"id": 1, "pasta": d}), "montando a peça")
            servidor._ATIVIDADE.clear()
            self._arq(d, "01 - Reels.mp4", 0)
            self.assertEqual(servidor.atividade({"id": 1, "pasta": d}), "renderizando o vídeo")

    def test_pasta_vazia_ou_parada(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(servidor.atividade({"id": 2, "pasta": d}), "lendo o pedido")
            servidor._ATIVIDADE.clear()
            self._arq(d, "fontes/peca.html", 3600)        # nada mudou há 1 h: não inventa
            self.assertEqual(servidor.atividade({"id": 2, "pasta": d}), "trabalhando")
        self.assertEqual(servidor.atividade({"id": 3, "pasta": ""}), "trabalhando")

    def test_cache_evita_varrer_a_pasta_a_cada_consulta(self):
        with tempfile.TemporaryDirectory() as d:
            self._arq(d, "fontes/referencias/a.jpg")
            self.assertEqual(servidor.atividade({"id": 4, "pasta": d}), "pesquisando referências")
            self._arq(d, "fontes/peca.html")
            self.assertEqual(servidor.atividade({"id": 4, "pasta": d}), "pesquisando referências")


class PaginaTests(unittest.TestCase):
    def test_escritorio_carregado_antes_do_app(self):
        html = (STATIC / "index.html").read_text(encoding="utf-8")
        self.assertLess(html.index("/escritorio.js"), html.index("/app.js"))

    def test_vista_classica_continua(self):
        js = (STATIC / "app.js").read_text(encoding="utf-8")
        self.assertIn("async function escritorioMesas()", js)
        self.assertIn("async function escritorioPixel()", js)
        self.assertIn('"esc-vista"', js)


if __name__ == "__main__":
    unittest.main()


class TemaPixelTests(unittest.TestCase):
    def test_tema_e_fonte_locais(self):
        html = (STATIC / "index.html").read_text(encoding="utf-8")
        self.assertIn("/tema-pixel.css", html)
        css = (STATIC / "tema-pixel.css").read_text(encoding="utf-8")
        for peso in (400, 600, 700, 800):
            self.assertIn(f"/fontes/nunito-{peso}.woff2", css)
            self.assertTrue((STATIC / "fontes" / f"nunito-{peso}.woff2").is_file())
        self.assertTrue((STATIC / "fontes" / "OFL-Nunito.txt").is_file())   # licença da fonte junto
        self.assertNotIn("Pixelify", css)
        self.assertEqual(servidor._TIPOS[".woff2"], "font/woff2")

    def test_sede_sempre_com_janela(self):
        html = (STATIC / "index.html").read_text(encoding="utf-8")
        for id_ in ('id="sede-canvas"', 'id="janela"', 'id="janela-fechar"', 'id="conteudo"'):
            self.assertIn(id_, html)
        self.assertNotIn('id="trocar-tema"', html)             # o visual antigo saiu
        js = (STATIC / "app.js").read_text(encoding="utf-8")
        self.assertIn("const TEMA_PIXEL = !APP && !EXPORTANDO;", js)
        self.assertNotIn('localStorage.getItem("tema")', js)

    def test_cada_area_tem_um_lugar_no_predio(self):
        js = (STATIC / "escritorio.js").read_text(encoding="utf-8")
        rotas = set(__import__("re").findall(r'rota: "([a-z]+)"', js))
        for r in ("painel", "agenda", "financeiro", "clientes", "tarefas", "pipeline", "escritorio", "trafego",
                  "googleads", "ecommerce", "social", "agentes", "skills", "uso", "whatsapp"):
            self.assertIn(r, rotas)

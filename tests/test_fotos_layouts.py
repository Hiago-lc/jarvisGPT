"""Fotos do produto (acervo, site, internet), layouts prontos e o manual curto dos criativos."""
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw

from haizen import executor
from haizen.producao import fotos, layouts


def _jpg(w=1000, h=1250, cor=(120, 60, 30)) -> bytes:
    b = io.BytesIO()
    Image.new("RGB", (w, h), cor).save(b, "JPEG")
    return b.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.p = Path(self.d.name)
        self.dd = patch("core.data_paths.data_dir", return_value=str(self.p / "dados"))
        self.dd.start()

    def tearDown(self):
        self.dd.stop()
        self.d.cleanup()


class FotosTests(Base):
    def test_acervo_converte_heic_e_pula_pecas_prontas(self):
        import pillow_heif
        m = self.p / "Loja"
        for pasta in ("01 - FOTOS", "03 - CRIATIVOS", "99 - Entrega"):
            (m / pasta).mkdir(parents=True)
        im = Image.new("RGB", (1200, 1600), "navy")
        ImageDraw.Draw(im).ellipse((200, 200, 900, 900), fill="white")
        pillow_heif.from_pillow(im).save(m / "01 - FOTOS" / "IMG_1.HEIC")
        (m / "01 - FOTOS" / "b.jpg").write_bytes(_jpg())
        (m / "01 - FOTOS" / "copia.jpg").write_bytes(_jpg())
        (m / "01 - FOTOS" / "mini.jpg").write_bytes(_jpg(200, 200))
        (m / "03 - CRIATIVOS" / "peca.jpg").write_bytes(_jpg(cor=(0, 200, 0)))
        (m / "99 - Entrega" / ".trabalho").write_text("1")
        (m / "99 - Entrega" / "x.jpg").write_bytes(_jpg(cor=(200, 0, 0)))
        a = fotos.acervo(m)
        self.assertEqual({x["original"] for x in a["fotos"]}, {"01 - FOTOS/IMG_1.HEIC", "01 - FOTOS/b.jpg"})
        conv = next(x for x in a["fotos"] if x["original"].endswith("HEIC"))
        self.assertTrue(conv["arquivo"].endswith(".jpg"))
        self.assertEqual(Image.open(conv["arquivo"]).size, (1200, 1600))
        self.assertIn(fotos.pasta_do_acervo(m), Path(conv["arquivo"]).parents)
        self.assertTrue(Path(a["folhas"][0]).is_file())
        with patch.object(fotos, "_abrir", side_effect=AssertionError("refez")):
            self.assertEqual(fotos.acervo(m), a)                     # guardado

    def test_site_so_publico(self):
        self.assertEqual(fotos.site_limpo("www.loja.com.br/colecao?x=1"), "https://www.loja.com.br")
        for ruim in ("localhost", "127.0.0.1", "http://10.0.0.5/x", "169.254.169.254", "file:///etc/passwd", "", "https://a:b@loja.com"):
            with self.assertRaises(ValueError):
                fotos.site_limpo(ruim)

    def _http(self, url, limite=0):
        self.urls.append(url)
        if "products.json" in url:
            return json.dumps({"products": [
                {"title": "Boné Urso", "handle": "bone", "variants": [{"price": "199.00", "available": True}], "images": [{"src": "https://cdn.x.com/bone.jpg"}]},
                {"title": "Camisa Polo Ralph Lauren Masculina Azul", "handle": "polo-azul", "vendor": "RL",
                 "variants": [{"price": "249.00", "compare_at_price": "399.00", "available": True}], "images": [{"src": "https://cdn.x.com/polo.jpg"}]}]}).encode()
        if "bing.com" in url:
            itens = [("https://foto.com/modelo.jpg", "https://marca.com/polo"), ("https://img.shutterstock.com/a.jpg", "https://shutterstock.com/a"),
                     ("https://foto.com/pequena.jpg", "https://outra.com/x"), ("http://192.168.0.1/x.jpg", "https://z.com")]
            return "".join('<a m="' + json.dumps({"murl": a, "purl": b, "t": "Polo"}).replace('"', "&quot;") + '">' for a, b in itens).encode()
        return _jpg(300, 300) if "pequena" in url else _jpg()

    def test_acha_no_site_e_procura_o_mesmo_produto_na_internet(self):
        self.urls = []
        with patch.object(fotos, "_http", side_effect=self._http):
            r = fotos.do_produto("polo azul", self.p, "loja.com.br")
        self.assertEqual([p["nome"] for p in r["produtos"]], ["Camisa Polo Ralph Lauren Masculina Azul"])
        self.assertEqual(r["produtos"][0]["preco"], "249.00")
        self.assertEqual([(x["origem"], x["link"]) for x in r["fotos"]],
                         [("site do cliente", "https://loja.com.br/products/polo-azul"), ("internet", "https://marca.com/polo")])
        self.assertTrue(any("Ralph+Lauren+Masculina+Azul" in u for u in self.urls))        # busca pelo nome da loja, não pelo pedido
        self.assertFalse(any("192.168" in u or "shutterstock" in u for u in self.urls))
        self.assertTrue(Path(r["folha"]).is_file())
        self.assertEqual(fotos.usadas_da_internet(self.p), [])
        (self.p / "fontes" / "peca.html").write_text('<img src="produto/internet-polo-azul-01-recorte.png">')
        self.assertEqual([x["link"] for x in fotos.usadas_da_internet(self.p)], ["https://marca.com/polo"])
        self.assertIn("https://marca.com/polo", executor._aviso_fotos_da_internet(self.p))

    def test_internet_fora_do_ar_nao_quebra(self):
        with patch.object(fotos, "_http", side_effect=OSError("sem rede")):
            r = fotos.do_produto("polo", self.p, "loja.com.br")
        self.assertEqual((r["fotos"], r["folha"]), ([], ""))


class LayoutsTests(Base):
    def _recorte(self):
        im = Image.new("RGBA", (700, 1000), (0, 0, 0, 0))
        ImageDraw.Draw(im).rounded_rectangle((60, 40, 640, 999), 160, fill=(160, 80, 40, 255))
        f = self.p / "r.png"
        im.save(f)
        return str(f)

    def test_todos_os_modelos_e_formatos(self):
        (self.p / "f.jpg").write_bytes(_jpg())
        f = str(self.p / "f.jpg")
        d = {"titulo": "Kit com duas", "destaque": "Polos", "palavra": "Férias", "preco": "398", "condicao": "em até 10x", "oferta": "R$ 398", "foto": f, "fotos": [f, f, f, f],
             "texto": "Piquet", "cor_nome": "Azul", "chamada": "Comprar", "etiqueta_esq": "Um", "etiqueta_dir": "Dois", "detalhe_foto": f, "linhas": ["20", "27"], "esquerda": "SÁ", "direita": "BADO", "itens": [{"foto": self._recorte(), "texto": "seg"}] * 5, "detalhes": [{"foto": f, "texto": "Gola firme"}] * 3, "recorte": self._recorte(), "recorte2": self._recorte(), "fundo": {"foto": f, "zoom": "200%"}, "fita": "Loja", "marca": "Loja", "cor_marca": "#7A1824"}
        for m in layouts.MODELOS:
            for fmt in ("feed", "stories"):
                r = layouts.montar(m, d, self.p / f"{m}-{fmt}.png", fmt)
                self.assertEqual(Image.open(r["arquivo"]).size, layouts.FORMATOS[fmt], m)
        self.assertIn("LAYOUT PRONTO", executor._layouts_na_checagem(self.p))

    def test_modelo_errado_explica(self):
        with self.assertRaises(ValueError):
            layouts.montar("nada", {}, self.p / "x.png")

    def test_texto_do_pedido_nao_vira_html(self):
        r = (self.p / "f.jpg").write_bytes(_jpg()) and layouts.montar("colagem", {"titulo": "<script>x</script>", "destaque": "A & B", "preco": "9", "fotos": [str(self.p / "f.jpg")] * 3}, self.p / "x.png")
        self.assertNotIn("<script>x", Path(r["html"]).read_text(encoding="utf-8") if Path(str(r["html"])).is_file() else str(r["html"]))

    def test_marca_e_direcao(self):
        im = Image.new("RGBA", (900, 200), (0, 0, 0, 0))
        g = ImageDraw.Draw(im)
        g.rectangle((0, 0, 180, 199), fill=(0, 0, 0, 255))
        g.rectangle((300, 60, 899, 140), fill=(0, 0, 0, 255))
        im.save(self.p / "logo.png")
        d = layouts.da_marca(self.p, {"logos": [str(self.p / "logo.png")], "cores": ["#000000", "#7A1824"]}, "Loja")
        self.assertEqual(d["cor_marca"], "#7A1824")
        self.assertEqual(Image.open(d["logo_clara"]).getpixel((50, 50))[:3], (255, 255, 255))
        self.assertLess(Image.open(d["simbolo_claro"]).width, 220)
        layouts.anotar_direcao(self.p, "faixas", d)
        layouts.anotar_direcao(self.p, "colagem", d)
        self.assertIn("Linguagem: produzida", (self.p / "fontes" / "direcao.md").read_text(encoding="utf-8"))
        self.assertEqual((self.p / "fontes" / "direcao.md").read_text(encoding="utf-8").count("Assinatura:"), 1)


class PedidoTests(Base):
    """As referências do dono mandam, e peça desenhada do zero volta sem gastar a checagem."""

    def setUp(self):
        super().setUp()
        self.t = self.p / "trab"
        (self.t / "fontes").mkdir(parents=True)

    def test_so_a_ultima_leva_e_cada_peca_com_a_sua_referencia(self):
        from haizen import pesquisa
        from haizen.central import anexos
        pasta = anexos.pasta()
        velhos = [f"20261221-2100{i:02d}-000-image.png" for i in range(30)]
        novos = ["20261222-103801-000-image.png", "20261222-103830-000-image.png"]
        for i, n in enumerate(velhos + novos):
            Image.new("RGB", (300, 400), (i * 7, 0, 0)).save(pasta / n)
        t = {"id": 1, "agente": "criativos", "pedido": "Kit 02 polos por R$ 398", "anexos": json.dumps(velhos + novos), "revisao_de": None}
        self.assertEqual(pesquisa.anexos_novos(t), novos)
        with patch("haizen.store.trabalho", return_value={"anexos": json.dumps(velhos)}):
            self.assertEqual(pesquisa.anexos_novos({**t, "revisao_de": 9}), novos)
            for texto, sim in (("mandei algumas referencias classicas assim", True), ("quero nesse estilo", True), ("troque o preço para 199", False)):
                self.assertEqual(pesquisa.mandou_referencia({**t, "revisao_de": 9, "ajuste": texto}), sim, texto)
        r = {"imagens": [{"n": 1, "tipo": "referencia", "pegar": "título fino"}, {"n": 2, "tipo": "rejeitada"}],
             "pecas": [{"nome": "Kit", "referencia": 1, "layout": "kit-duplo"}, {"nome": "X", "referencia": 7, "layout": "inventado"}]}
        with patch("haizen.repertorio._visual", side_effect=AssertionError("não devia procurar no Pinterest")):
            txt = pesquisa.preparar(t, self.t, lambda x: None, lambda *a, **k: r)
        self.assertIn("siga `ref-01.jpg`, layout `kit-duplo`", txt)
        self.assertNotIn("inventado", txt)
        self.assertTrue((self.t / "fontes" / "referencias" / "prancha.jpg").is_file())
        self.assertEqual(len(executor.plano_do_pedido(self.t)), 2)

    def test_prints_com_o_mesmo_nome_nao_duplicam(self):
        from haizen.central import anexos
        ids = [f"20261221-21000{i}-000-image.png" for i in range(3)]
        for i, n in enumerate(ids):
            Image.new("RGB", (300 + i * 40, 400), (i * 60, 9, 0)).save(anexos.pasta() / n)
        for _ in range(3):
            anexos.copiar_para(ids, self.p / "mat")
        self.assertEqual(len(list((self.p / "mat").iterdir())), 3)

    def test_desenhada_do_zero_volta_e_fica_a_melhor_versao(self):
        f = self.t / "01 - Feed.png"
        f.write_bytes(b"zero")
        pedidos, notas = [], iter([(7, False, ["a"]), (5, False, ["b"])])

        def produzir(prompt, *a, **k):
            pedidos.append(prompt)
            (self.t / "fontes" / "medidas").mkdir(exist_ok=True)
            (self.t / "fontes" / "medidas" / "01 - Feed.json").write_text('{"layout": "kit-duplo", "avisos": []}')
            f.write_bytes(b"v%d" % len(pedidos))
            return {"result": "ok", "session_id": "s"}
        with patch.object(executor, "executar_producao", side_effect=produzir), patch.object(executor, "arrumar_entrega"), \
                patch.object(executor, "_avaliar_pecas", side_effect=lambda *a: next(notas)):
            r = executor.checar_qualidade({"id": 1, "agente": "criativos"}, self.t, {"result": "", "session_id": "s"})
        self.assertIn("montar_peca", pedidos[0])
        self.assertEqual(f.read_bytes(), b"v1")                 # a nota 7, não a 5 que veio depois
        self.assertIn("nota 7/10", r["result"])

    def test_so_ideia_escrita_libera_peca_com_foto(self):
        f = self.t / "01.png"
        f.write_bytes(b"x")
        d = self.t / "fontes" / "direcao.md"
        (self.t / "fontes" / "peca.html").write_text('<img src="recortes/internet-polo-01-recorte.png">')
        for texto, livre in (("Sem layout: o dono quer simples", False), ("Conceito próprio: limpo", False),
                             ("Conceito próprio: a polo dobrada vira o envelope do convite da festa", True)):
            d.write_text(texto, encoding="utf-8")
            self.assertEqual(executor.sem_layout(self.t, [f]), [] if livre else ["01.png"], texto)

    def test_layout_sem_oferta_nem_monta(self):
        for m, falta in (("ritmo", "itens"), ("oferta-dividida", "preco"), ("palavra-gigante", "detalhes")):
            with self.assertRaises(ValueError) as e:
                layouts.montar(m, {"destaque": "Polo", "palavra": "2027", "recorte": "x.png", "chamada": "Ver"}, self.p / "x.png")
            self.assertIn(falta, str(e.exception))

    def test_sem_layout_com_motivo_passa(self):
        f = self.t / "01.png"
        f.write_bytes(b"x")
        self.assertEqual(executor.sem_layout(self.t, [f]), ["01.png"])
        (self.t / "fontes" / "direcao.md").write_text("Sem layout: carrossel educativo")
        self.assertEqual(executor.sem_layout(self.t, [f]), [])


class ManualTests(Base):
    def test_criativos_tem_manual_curto_e_designer_o_completo(self):
        with patch.object(executor, "pasta_haizen", return_value=None):
            c = executor.instrucoes_da_pasta(self.p, None, None, "criativos")
            g = executor.instrucoes_da_pasta(self.p, None, None, "designer")
        self.assertLess(len(c), 16000)
        self.assertGreater(len(g), 15000)
        self.assertIn("Pensamento criativo", c)
        self.assertIn("12 jeitos de a imagem falar", g)
        self.assertIn("Pensamento criativo", g)                     # vale para todo agente visual
        self.assertIn("O que faz a peça vender", c)                 # o manual curto já perdeu isto e as skills uma vez
        with patch("haizen.skills.instrucoes", return_value=["## Skills", "- `ad-creative`: x.", "- `canvas-design`: y."]), patch.object(executor, "pasta_haizen", return_value=None):
            s = executor.instrucoes_da_pasta(self.p, None, None, "criativos")
        self.assertIn("ad-creative", s)
        self.assertNotIn("canvas-design", s)
        for x in ("fotos_do_produto", "montar_peca", "acervo", "PERGUNTA:"):
            self.assertIn(x, c)


if __name__ == "__main__":
    unittest.main()

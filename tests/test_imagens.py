import base64
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")


class ImagensTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"JARVIS_DATA_DIR": self.dir.name, "GEMINI_API_KEY": "g",
                                                "OPENAI_API_KEY": "o", "PEXELS_API_KEY": "p",
                                                "UNSPLASH_ACCESS_KEY": "u", "HAIZEN_IMAGENS_IA_MES": "3",
                                                "CLOUDFLARE_API_TOKEN": "", "CLOUDFLARE_ACCOUNT_ID": "",
                                                "PIXABAY_API_KEY": "", "HAIZEN_IMAGENS_ORDEM": ""})
        self.env.start()
        from haizen.producao import imagens
        self.im = imagens

    def tearDown(self):
        self.env.stop()
        self.dir.cleanup()

    def _saida(self, nome="fundo.png"):
        return Path(self.dir.name, "trabalho", nome)

    def test_proporcao(self):
        self.assertEqual(self.im.proporcao(1080, 1350), "4:5")
        self.assertEqual(self.im.proporcao(1080, 1920), "9:16")
        self.assertEqual(self.im.proporcao(1080, 1080), "1:1")

    def test_gemini_gera_e_pede_sem_texto(self):
        resposta = {"candidates": [{"content": {"parts": [{"inlineData": {"data": base64.b64encode(PNG).decode()}}]}}]}
        with mock.patch.object(self.im, "_req", return_value=json.dumps(resposta).encode()) as req:
            r = self.im.gerar("dark green christmas flat lay", self._saida())
        self.assertEqual(r["fonte"], "gemini")
        self.assertEqual(self._saida().read_bytes(), PNG)
        corpo = req.call_args.args[2]
        self.assertIn("No text", corpo["contents"][0]["parts"][0]["text"])
        self.assertEqual(corpo["generationConfig"]["imageConfig"]["aspectRatio"], "4:5")
        self.assertEqual(self.im.situacao()["ia_no_mes"], 1)

    def test_troca_para_openai_e_pausa_a_que_falhou(self):
        def req(metodo, url, corpo=None, cab=None, timeout=180):
            if "googleapis" in url:
                raise self.im.FalhaFonte("limite ou sem crédito (429)", pausa=3600)
            return json.dumps({"data": [{"b64_json": base64.b64encode(PNG).decode()}]}).encode()
        with mock.patch.object(self.im, "_req", side_effect=req):
            r = self.im.gerar("cena", self._saida())
        self.assertEqual(r["fonte"], "openai")
        s = self.im.situacao()["fontes"]
        self.assertFalse(s["gemini"]["pronta"])
        self.assertIn("pausa", s["gemini"]["estado"])
        with mock.patch.object(self.im, "_req", side_effect=req) as chamado:   # na próxima, nem tenta o Gemini
            self.im.gerar("cena 2", self._saida("b.png"))
        self.assertTrue(all("openai" in c.args[1] for c in chamado.call_args_list))

    def test_teto_mensal(self):
        with mock.patch.object(self.im, "_req",
                               return_value=json.dumps({"data": [{"b64_json": base64.b64encode(PNG).decode()}]}).encode()):
            for i in range(3):
                self.im.gerar("x", self._saida(f"{i}.png"), fonte="openai")
            with self.assertRaisesRegex(self.im.SemFonte, "teto"):
                self.im.gerar("x", self._saida("4.png"))

    def test_sem_chave_nenhuma(self):
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "", "OPENAI_API_KEY": ""}):
            with self.assertRaisesRegex(self.im.SemFonte, "sem chave"):
                self.im.gerar("x", self._saida())

    def test_buscar_fotos_junta_bancos_e_grava_creditos(self):
        pexels = {"photos": [{"id": 1, "src": {"original": "https://img/p1.jpg"}, "width": 4000, "height": 6000,
                              "photographer": "Ana", "url": "https://pexels.com/1", "alt": "enfeites"}]}
        unsplash = {"results": [{"id": "u9", "urls": {"raw": "https://img/u9?x=1"}, "width": 3000, "height": 4500,
                                 "user": {"name": "Bia"}, "links": {"html": "https://unsplash.com/u9",
                                                                     "download_location": "https://api/u9/download"},
                                 "alt_description": "luzes"}]}

        def req(metodo, url, corpo=None, cab=None, timeout=180):
            if url.startswith(self.im.PEXELS_URL):
                return json.dumps(pexels).encode()
            if url.startswith(self.im.UNSPLASH_URL):
                return json.dumps(unsplash).encode()
            return b"jpg"
        pasta = Path(self.dir.name, "trabalho", "fontes", "fotos")
        with mock.patch.object(self.im, "_req", side_effect=req) as chamado:
            r = self.im.buscar_fotos("christmas ornaments", pasta)
        self.assertEqual([f["fonte"] for f in r["fotos"]], ["pexels", "unsplash"])     # maior resolução primeiro
        creditos = (pasta / "creditos.txt").read_text(encoding="utf-8")
        self.assertIn("Ana (Pexels)", creditos)
        self.assertIn("Bia (Unsplash)", creditos)
        self.assertTrue(any("download" in c.args[1] for c in chamado.call_args_list))  # regra da Unsplash
        self.assertEqual(self.im.situacao()["ia_no_mes"], 0)                           # banco não conta no teto


class FontesGratisTests(ImagensTests):
    def test_cloudflare_primeiro_recorta_na_proporcao_e_nao_conta_no_teto(self):
        import io
        from PIL import Image
        quadrada = io.BytesIO()
        Image.new("RGB", (1024, 1024), "green").save(quadrada, "JPEG")
        resposta = {"success": True, "result": {"image": base64.b64encode(quadrada.getvalue()).decode()}}
        with mock.patch.dict(os.environ, {"CLOUDFLARE_API_TOKEN": "c", "CLOUDFLARE_ACCOUNT_ID": "acc"}), \
                mock.patch.object(self.im, "_req", return_value=json.dumps(resposta).encode()) as req:
            for i in range(4):                       # passa do teto (3) porque é a cota grátis
                r = self.im.gerar("cena", self._saida(f"{i}.png"))
        self.assertEqual(r["fonte"], "cloudflare")
        self.assertIn("/accounts/acc/ai/run/@cf/black-forest-labs/flux-2-klein-4b", req.call_args.args[1])
        with Image.open(self._saida("3.png")) as im:
            self.assertEqual(im.size, (1080, 1350))
        self.assertEqual(self.im.situacao()["ia_no_mes"], 0)

    def test_cloudflare_manda_referencias_pequenas_e_estilo_3d(self):
        import io
        from PIL import Image
        base = Path(self.dir.name, "base.png")
        Image.new("RGBA", (1600, 900), (10, 200, 90, 128)).save(base)
        out = io.BytesIO()
        Image.new("RGB", (1088, 1344), "green").save(out, "PNG")
        resposta = json.dumps({"result": {"image": base64.b64encode(out.getvalue()).decode()}}).encode()
        env = {"CLOUDFLARE_API_TOKEN": "c", "CLOUDFLARE_ACCOUNT_ID": "acc"}
        with mock.patch.dict(os.environ, env), mock.patch.object(self.im, "_req", return_value=resposta) as req:
            self.im.gerar("same character as image 0", self._saida(), referencias=[base], estilo="3d")
        corpo = req.call_args.args[2]
        self.assertIn(b'name="input_image_0"', corpo)
        self.assertIn(b"3D render", corpo)
        self.assertNotIn(b"Photorealistic", corpo)
        self.assertIn(b"1344", corpo)
        with Image.open(io.BytesIO(self.im._referencia_pequena(base))) as im:
            self.assertLess(max(im.size), 512)

    def test_sem_referencia_cai_no_modelo_reserva_e_com_referencia_nao(self):
        import io
        from PIL import Image
        base = Path(self.dir.name, "base.png")
        Image.new("RGB", (64, 64)).save(base)
        out = io.BytesIO()
        Image.new("RGB", (1024, 1024)).save(out, "PNG")

        def req(metodo, url, corpo=None, cab=None, timeout=180):
            if "flux-2" in url:
                raise self.im.FalhaFonte("HTTP 400")
            return json.dumps({"result": {"image": base64.b64encode(out.getvalue()).decode()}}).encode()
        env = {"CLOUDFLARE_API_TOKEN": "c", "CLOUDFLARE_ACCOUNT_ID": "acc", "GEMINI_API_KEY": "", "OPENAI_API_KEY": ""}
        with mock.patch.dict(os.environ, env), mock.patch.object(self.im, "_req", side_effect=req):
            self.assertEqual(self.im.gerar("cena", self._saida())["fonte"], "cloudflare")
            with self.assertRaises(self.im.SemFonte):        # perderia o personagem: avisa em vez de disfarçar
                self.im.gerar("cena", self._saida("b.png"), referencias=[base])

    def test_pixabay(self):
        hits = {"hits": [{"id": 5, "largeImageURL": "https://px/5.jpg", "imageWidth": 4000, "imageHeight": 6000,
                          "user": "Caio", "pageURL": "https://pixabay.com/5", "tags": "christmas"}]}

        def req(metodo, url, corpo=None, cab=None, timeout=180):
            if url.startswith(self.im.PIXABAY_URL):
                self.assertIn("orientation=vertical", url)
                return json.dumps(hits).encode()
            if url.startswith(self.im.UNSPLASH_URL):
                return json.dumps({"results": []}).encode()
            return b"jpg"
        with mock.patch.dict(os.environ, {"PIXABAY_API_KEY": "k", "PEXELS_API_KEY": ""}), \
                mock.patch.object(self.im, "_req", side_effect=req):
            r = self.im.buscar_fotos("christmas", Path(self.dir.name, "f"))
        self.assertEqual([f["fonte"] for f in r["fotos"]], ["pixabay"])


class RegrasDoAgenteTests(unittest.TestCase):
    def test_prompt_pede_fundo_fotografico_e_protege_o_cliente(self):
        texto = Path(__file__).resolve().parents[1].joinpath("haizen", "executor.py").read_text(encoding="utf-8")
        self.assertNotIn("Não existe gerador de imagens por IA aqui", texto)
        self.assertIn("fundo FOTOGRÁFICO", texto)
        self.assertIn("NUNCA use foto de banco ou gerada para representar o produto", texto)

    def test_chaves_nao_vao_para_o_agente(self):
        from haizen import executor
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "segredo", "PEXELS_API_KEY": "x"}):
            env = executor._ambiente_assinatura()
            self.assertNotIn("GEMINI_API_KEY", env)
            self.assertNotIn("PEXELS_API_KEY", env)
            self.assertNotIn("GEMINI_API_KEY", executor.env_mcp(executor.MCP_PRODUCAO))
            self.assertEqual(executor.env_mcp(executor.MCP_PRODUCAO, chaves=True)["GEMINI_API_KEY"], "segredo")


if __name__ == "__main__":
    unittest.main()

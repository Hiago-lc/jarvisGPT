import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from haizen.producao import midia_web as mw


class FalsoIG:
    def __init__(self, posts, filhos=None):
        self.p, self.f = posts, filhos or []

    def contas(self):
        return [{"ig_id": "1", "username": "staylle"}]

    def _get(self, caminho, tk=None, **params):
        if caminho.endswith("/children"):
            return {"data": self.f}
        return {"data": self.p, "paging": {}}

    def outro_perfil(self, ig_id, u, limite=25):
        return {"username": u, "posts": []}


class MidiaWebTests(unittest.TestCase):
    def test_codigo(self):
        self.assertEqual(mw.codigo_instagram("https://www.instagram.com/reel/DAbc-12_x/?igsh=1"), "DAbc-12_x")
        self.assertEqual(mw.codigo_instagram("https://instagram.com/staylle/p/XYZ/"), "XYZ")
        self.assertEqual(mw.codigo_instagram("https://youtu.be/abc"), "")

    def _rodar(self, falso, url):
        import sys
        import types
        mod = types.ModuleType("haizen.social.instagram")
        for n in ("contas", "_get", "outro_perfil"):
            setattr(mod, n, getattr(falso, n))
        with tempfile.TemporaryDirectory() as d, \
                patch.dict(sys.modules, {"haizen.social.instagram": mod}), \
                patch("haizen.social.instagram", mod, create=True), \
                patch.object(mw, "_baixar_arquivo", side_effect=lambda u, dest: (dest.write_bytes(b"x"), dest)[1]), \
                patch.object(mw, "_pelo_yt_dlp", side_effect=RuntimeError("login required")):
            import haizen.social
            with patch.object(haizen.social, "instagram", mod, create=True):
                return mw.baixar_video(url, Path(d) / "videos")

    def test_reel_da_conta_ligada_vem_pela_meta(self):
        falso = FalsoIG([{"id": "9", "media_type": "VIDEO", "media_url": "https://cdn/v.mp4",
                          "permalink": "https://www.instagram.com/reel/AAA111/"}])
        r = self._rodar(falso, "https://www.instagram.com/reel/AAA111/?igsh=x")
        self.assertTrue(r.startswith("OK pela API da Meta (@staylle)"), r)
        self.assertIn("ig-AAA111.mp4", r)

    def test_carrossel_baixa_todos_os_itens(self):
        falso = FalsoIG([{"id": "9", "media_type": "CAROUSEL_ALBUM", "permalink": "https://www.instagram.com/p/CCC/"}],
                        [{"media_type": "VIDEO", "media_url": "u1"}, {"media_type": "IMAGE", "media_url": "u2"}])
        r = self._rodar(falso, "https://www.instagram.com/p/CCC/")
        self.assertIn("ig-CCC-01.mp4", r)
        self.assertIn("ig-CCC-02.jpg", r)

    def test_post_de_fora_explica_o_que_fazer(self):
        r = self._rodar(FalsoIG([]), "https://www.instagram.com/reel/ZZZ/")
        self.assertTrue(r.startswith("FALHOU"))
        self.assertIn("@ do perfil", r)


if __name__ == "__main__":
    unittest.main()

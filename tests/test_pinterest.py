import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from haizen.producao import visual as v


def _jpg(cor):
    b = io.BytesIO()
    Image.new("RGB", (736, 900), cor).save(b, "JPEG")
    return b.getvalue()


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class PinterestTests(unittest.TestCase):
    def test_baixa_pins_e_monta_grade(self):
        resultados = [{"id": str(i), "grid_title": f"Banner {i}",
                       "images": {"736x": {"url": f"https://i.pinimg.com/736x/{i}.jpg"},
                                  "orig": {"url": f"https://i.pinimg.com/originals/{i}.jpg"}}} for i in range(6)]
        resultados.append({"id": "99", "is_promoted": True, "images": {"736x": {"url": "https://x/ad.jpg"}}})
        pedidos = []

        def abrir(req, timeout=0):
            url = req.full_url if hasattr(req, "full_url") else req
            pedidos.append(url)
            if "BaseSearchResource" in url:
                return Resp(json.dumps({"resource_response": {"data": {"results": resultados}}}).encode())
            return Resp(_jpg((200, 100, 50)))
        with tempfile.TemporaryDirectory() as d, patch.object(v.urllib.request, "urlopen", side_effect=abrir):
            r = v._pinterest("banner moda masculina", Path(d), n=5)
            self.assertTrue(Path(r["arquivo"]).is_file())
            self.assertEqual(len(r["pins"]), 5)
            self.assertTrue(all(Path(p["arquivo"]).is_file() for p in r["pins"]))
            self.assertFalse(any("ad.jpg" in u for u in pedidos))           # anúncio pago do Pinterest fica fora
            self.assertIn("banner+moda+masculina", pedidos[0])
            self.assertEqual(r["pins"][0]["link"], "https://br.pinterest.com/pin/0/")

    def test_sem_resultado_avisa(self):
        with tempfile.TemporaryDirectory() as d, patch.object(
                v.urllib.request, "urlopen",
                return_value=Resp(json.dumps({"resource_response": {"data": {"results": []}}}).encode())):
            with self.assertRaises(RuntimeError):
                v._pinterest("nada", Path(d))


if __name__ == "__main__":
    unittest.main()

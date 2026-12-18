import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock


class VideoDoChatNoTrafegoTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.p = mock.patch("core.data_paths.data_dir", return_value=self.dir.name)
        self.p.start()
        from haizen.central import anexos
        self.anexo = anexos.salvar("Natal São Lourenço.mov", b"v" * 50)

    def tearDown(self):
        self.p.stop()
        self.dir.cleanup()

    def test_citado_pelo_id_vira_peca(self):
        from haizen import trafego
        achados = trafego.arquivos_citados(f"Usar o vídeo [anexo:{self.anexo['id']}] no anúncio novo")
        self.assertEqual([f.name for f in achados], [self.anexo["id"]])
        achados = trafego.arquivos_citados(f"vídeo {self.anexo['id']}, 9:16")
        self.assertEqual([f.name for f in achados], [self.anexo["id"]])

    def test_upload_de_midia_aceita_o_anexo(self):
        from haizen.trafego import envio, mcp_meta
        with mock.patch.object(envio, "subir_video", return_value={"video_id": "77"}) as subir:
            r = mcp_meta.ads_upload_media.__wrapped__("act_1", f"[anexo:{self.anexo['id']}]") \
                if hasattr(mcp_meta.ads_upload_media, "__wrapped__") else mcp_meta.ads_upload_media("act_1", self.anexo["id"])
        self.assertEqual(r.get("video_id"), "77", r)
        self.assertTrue(str(subir.call_args.args[1]).endswith(self.anexo["id"]))

    def test_upload_de_midia_ainda_recusa_fora_das_pastas(self):
        from haizen.trafego import mcp_meta
        fora = Path(tempfile.mkdtemp()) / "x.mp4"
        fora.write_bytes(b"x")
        f = getattr(mcp_meta.ads_upload_media, "__wrapped__", mcp_meta.ads_upload_media)
        self.assertIn("erro", f("act_1", str(fora)))


class VideoEmPartesTests(unittest.TestCase):
    def test_video_grande_vai_em_partes_e_repete_a_que_falhou(self):
        from haizen.trafego import envio
        arq = Path(tempfile.mkdtemp()) / "grande.mov"
        arq.write_bytes(b"a" * 1000)
        fases, falhou = [], {"n": 0}

        def http(metodo, url, dados=None, cab=None, timeout=300):
            if metodo == "GET":
                return {"status": {"video_status": "ready"}, "picture": "p"}
            texto = dados.decode("latin-1")
            fase = texto.split('name="upload_phase"\r\n\r\n')[1].split("\r\n")[0]
            fases.append(fase)
            if fase == "start":
                return {"upload_session_id": "s1", "video_id": "v9", "start_offset": "0", "end_offset": "400"}
            if fase == "transfer":
                inicio = int(texto.split('name="start_offset"\r\n\r\n')[1].split("\r\n")[0])
                if inicio == 400 and not falhou["n"]:
                    falhou["n"] = 1
                    raise envio.ErroEnvio("caiu")
                fim = min(inicio + 400, 1000)
                return {"start_offset": str(fim), "end_offset": str(min(fim + 400, 1000))}
            return {"success": True}
        with mock.patch.object(envio, "token", return_value="T"), mock.patch.object(envio, "_http", side_effect=http), \
                mock.patch.object(envio, "LIMITE_ENVIO_UNICO", 100), mock.patch.object(envio.time, "sleep"):
            r = envio.subir_video("1", arq, "Natal")
        self.assertEqual(r["video_id"], "v9")
        self.assertEqual(fases, ["start", "transfer", "transfer", "transfer", "transfer", "finish"])


if __name__ == "__main__":
    unittest.main()

import json
import os
import tempfile
import time
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock


class CanvaTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        chave = Path(self.dir.name, "chave")
        from cryptography.fernet import Fernet
        chave.write_bytes(Fernet.generate_key())
        self.env = mock.patch.dict(os.environ, {"JARVIS_DATA_DIR": self.dir.name, "HAIZEN_CHAVE_ARQUIVO": str(chave),
                                                "HAIZEN_URL_PUBLICA": "https://atlas.exemplo", "CANVA_MCP_URL": ""})
        self.env.start()
        self.p = mock.patch("core.data_paths.data_dir", return_value=self.dir.name)
        self.p.start()
        from haizen import canva
        self.c = canva
        canva._SESSAO.clear()

    def tearDown(self):
        self.p.stop()
        self.env.stop()
        self.dir.cleanup()

    def test_segredos_criptografados_e_url_de_autorizacao_com_pkce(self):
        self.c.salvar_app("cid-123", "segredo-xyz")
        bruto = Path(self.dir.name, "canva.json").read_text()
        self.assertNotIn("segredo-xyz", bruto)
        self.assertNotIn("cid-123", bruto)
        with mock.patch.object(self.c, "_http", return_value=(404, {}, b"")):
            url = self.c.url_autorizacao("https://atlas.exemplo/canva/retorno")
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        self.assertTrue(url.startswith(self.c.AUTORIZAR_PADRAO))
        self.assertEqual(q["client_id"], "cid-123")
        self.assertEqual(q["code_challenge_method"], "S256")
        self.assertEqual(q["redirect_uri"], "https://atlas.exemplo/canva/retorno")

    def _conectar(self):
        self.c.salvar_app("cid", "sec")
        with mock.patch.object(self.c, "_http", return_value=(404, {}, b"")):
            url = self.c.url_autorizacao("https://atlas.exemplo/canva/retorno")
        state = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))["state"]
        token = {"access_token": "AT1", "refresh_token": "RT1", "expires_in": 3600}
        with mock.patch.object(self.c, "_http", return_value=(200, {}, json.dumps(token).encode())) as h, \
                mock.patch.object(self.c, "_nome_usuario", return_value=""):
            self.c.concluir(state, "CODE")
        campos = dict(urllib.parse.parse_qsl(h.call_args.args[2].decode()))
        self.assertEqual(campos["grant_type"], "authorization_code")
        self.assertIn("code_verifier", campos)
        self.assertTrue(self.c.situacao()["conectado"])

    def test_chamada_mcp_com_sessao_sse_e_renovacao_do_token(self):
        self._conectar()
        chamadas = []

        def http(metodo, url, corpo=None, cab=None, timeout=90):
            if "oauth/token" in url:
                return 200, {}, json.dumps({"access_token": "AT2", "refresh_token": "RT2", "expires_in": 3600}).encode()
            msg = json.loads(corpo)
            chamadas.append((msg.get("method"), cab.get("Authorization"), cab.get("Mcp-Session-Id")))
            if msg.get("method") == "initialize":
                return 200, {"Content-Type": "application/json", "Mcp-Session-Id": "S1"}, json.dumps(
                    {"jsonrpc": "2.0", "id": 1, "result": {}}).encode()
            if msg.get("method") == "notifications/initialized":
                return 202, {}, b""
            sse = f'event: message\ndata: {json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": {"content": [{"type": "text", "text": "design pronto"}]}})}\n\n'
            return 200, {"Content-Type": "text/event-stream"}, sse.encode()
        d = json.loads(Path(self.dir.name, "canva.json").read_text())
        d["vence"] = time.time() - 10                       # token vencido: renova antes
        Path(self.dir.name, "canva.json").write_text(json.dumps(d))
        with mock.patch.object(self.c, "_http", side_effect=http):
            r = self.c.usar("generate-design", {"query": "post de Natal"})
        self.assertEqual(r["texto"], "design pronto")
        self.assertEqual([c[0] for c in chamadas], ["initialize", "notifications/initialized", "tools/call"])
        self.assertTrue(all(c[1] == "Bearer AT2" for c in chamadas))
        self.assertEqual(chamadas[-1][2], "S1")

    def test_link_publico_temporario(self):
        f = Path(self.dir.name, "trabalho", "foto.jpg")
        f.parent.mkdir()
        f.write_bytes(b"jpg")
        url = self.c.link_publico(f)
        self.assertTrue(url.startswith("https://atlas.exemplo/canva/arquivo/"))
        token = url.split("/")[5]
        self.assertEqual(self.c.arquivo_do_link(token), f.resolve())
        self.assertIsNone(self.c.arquivo_do_link("inventado"))
        with mock.patch.object(self.c.time, "time", return_value=time.time() + 4000):
            self.assertIsNone(self.c.arquivo_do_link(token))

    def test_sem_conexao_avisa(self):
        with self.assertRaisesRegex(self.c.ErroCanva, "não está conectado"):
            self.c.usar("generate-design", {})


if __name__ == "__main__":
    unittest.main()

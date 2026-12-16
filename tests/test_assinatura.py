import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from haizen import assinatura as A


def _iso(ts):
    import datetime as dt
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).isoformat().replace("+00:00", "Z")


class JanelaTests(unittest.TestCase):
    def test_sessao_e_ritmo(self):
        agora = 1_000_000.0
        j = A.janela({"utilization": 9.0, "resets_at": _iso(agora + 5 * 3600 - 9 * 60)}, 5 * 3600, agora)
        self.assertEqual(j["pct"], 9.0)
        self.assertEqual(j["decorrido_s"], 9 * 60)
        self.assertAlmostEqual(j["passado"], 0.03, places=2)

    def test_semana_dia_5_folga(self):
        agora = 2_000_000.0
        j = A.janela({"utilization": 21.0, "resets_at": _iso(agora + 2.2 * 86400)}, 7 * 86400, agora)
        self.assertEqual(j["decorrido_s"] // 86400 + 1, 5)
        self.assertEqual(A.veredito(j, None)["nivel"], "ok")

    def test_ritmo_alto(self):
        agora = 3_000_000.0
        j = A.janela({"utilization": 80.0, "resets_at": _iso(agora + 4 * 86400)}, 7 * 86400, agora)
        v = A.veredito(j, None)
        self.assertEqual(v["nivel"], "alto")
        self.assertGreater(v["limite_em"], time.time())

    def test_sem_dados(self):
        self.assertIsNone(A.janela(None, 3600, 0))
        self.assertIsNone(A.janela({"utilization": None}, 3600, 0))


class LimitesTests(unittest.TestCase):
    def setUp(self):
        A._cache.clear()

    def _login(self, d, expira_ms):
        pasta = Path(d, ".claude"); pasta.mkdir()
        (pasta / ".credentials.json").write_text(json.dumps({"claudeAiOauth": {
            "accessToken": "tok-secreto", "refreshToken": "r", "expiresAt": expira_ms, "subscriptionType": "pro"}}))
        return pasta

    def test_le_o_login_e_nao_devolve_o_token(self):
        with tempfile.TemporaryDirectory() as d:
            pasta = self._login(d, (time.time() + 3600) * 1000)
            agora = time.time()
            resp = {"five_hour": {"utilization": 9.0, "resets_at": _iso(agora + 4 * 3600)},
                    "seven_day": {"utilization": 21.0, "resets_at": _iso(agora + 2 * 86400)}}
            with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(pasta)}, clear=False), \
                    mock.patch.dict(os.environ, {}, clear=False) as env, mock.patch.object(A, "_buscar", return_value=resp) as b:
                env.pop("CLAUDE_CODE_OAUTH_TOKEN", None)
                r = A.limites()
            b.assert_called_once_with("tok-secreto")
            self.assertTrue(r["ok"]); self.assertEqual(r["plano"], "pro")
            self.assertEqual(r["sessao"]["pct"], 9.0); self.assertEqual(r["semana"]["pct"], 21.0)
            self.assertNotIn("tok-secreto", json.dumps(r))
            before = (pasta / ".credentials.json").read_text()
            self.assertIn("tok-secreto", before)            # o arquivo de login fica intocado

    def test_token_vencido_nao_renova(self):
        with tempfile.TemporaryDirectory() as d:
            pasta = self._login(d, (time.time() - 60) * 1000)
            with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(pasta)}, clear=False) as env, \
                    mock.patch.object(A, "_buscar") as b:
                env.pop("CLAUDE_CODE_OAUTH_TOKEN", None)
                r = A.limites()
            b.assert_not_called()
            self.assertFalse(r["ok"]); self.assertIn("renovar", r["erro"])

    def test_sem_login(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": d}, clear=False) as env:
            env.pop("CLAUDE_CODE_OAUTH_TOKEN", None)
            r = A.limites()
        self.assertFalse(r["ok"]); self.assertIn("sudo jarvis claude", r["erro"])


if __name__ == "__main__":
    unittest.main()

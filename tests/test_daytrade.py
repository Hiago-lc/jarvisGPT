import math
import os
import tempfile
import time
import datetime as dt
import unittest
from unittest import mock


def serie(n=300, base=300_000.0, tend=0.0006, onda=0.004, t0=None, vol=1_000_000):
    t0 = t0 or int(time.time()) - n * 300
    out, p = [], base
    for i in range(n):
        o = p
        c = o * (1 + tend + onda * math.sin(i / 4))
        h, l = max(o, c) * 1.0015, min(o, c) * 0.9985
        out.append({"t": t0 + i * 300, "o": o, "h": h, "l": l, "c": c, "v": vol, "fechada": True})
        p = c
    return out


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        from core import data_paths
        self.dd = mock.patch.object(data_paths, "data_dir", return_value=self.tmp.name)
        self.dd.start()
        from haizen.trade import daytrade
        self.d = daytrade
        daytrade.ESTADO.update(precos={}, eventos=[])
        daytrade._VISTAS.clear()

    def tearDown(self):
        self.dd.stop()
        self.tmp.cleanup()


class EstrategiaTests(Base):
    def test_rompimento_com_volume_da_sinal_com_stop_e_alvo(self):
        vs = serie(120, tend=0.0, onda=0.002)
        topo = max(v["h"] for v in vs[-13:-1])
        vs[-1] = {**vs[-1], "c": topo * 1.004, "h": topo * 1.005, "v": 3_000_000}
        vs[-2] = {**vs[-2], "c": topo * 0.999}
        c = self.d.config()
        c["estrategias"]["vwap"]["ligada"] = False
        with mock.patch.object(self.d.indicadores, "mme", side_effect=lambda v, n: [v[-1] * 0.99] * len(v)):
            s = self.d.sinal("BTCBRL", vs, c, vs[0]["t"])
        self.assertEqual(s["estrategia"], "rompimento")
        self.assertLess(s["stop"], s["entrada"])
        self.assertAlmostEqual((s["alvo"] - s["entrada"]) / (s["entrada"] - s["stop"]), 2.0, places=5)

    def test_tamanho_pelo_risco_e_teto(self):
        c = self.d.config()
        q = self.d.tamanho({"entrada": 100.0, "stop": 99.0}, 10_000, 10_000, c)
        self.assertAlmostEqual(q, 50.0)                      # 0,5% de 10 mil / R$ 1 = 50
        q = self.d.tamanho({"entrada": 100.0, "stop": 99.99}, 10_000, 10_000, c)
        self.assertLessEqual(q * 100, 5000.01)               # teto de 50% numa posição

    def test_plano_limita_parametros(self):
        c = self.d.config()
        out = self.d._limitar({"BTCBRL": {"rompimento": {"ligada": False, "k_atr": 99, "rr": 0.1}},
                               "DOGEBRL": {"vwap": {}}}, c)
        self.assertEqual(list(out), ["BTCBRL"])
        self.assertEqual(out["BTCBRL"]["rompimento"]["k_atr"], 3.0)
        self.assertEqual(out["BTCBRL"]["rompimento"]["rr"], 1.2)
        self.assertFalse(out["BTCBRL"]["rompimento"]["ligada"])


class MaquinaDoTempoTests(Base):
    def test_probabilidades_somam_100_e_alvo_perto_bate_mais(self):
        hist = serie(2000, tend=0.0, onda=0.003)
        perto = self.d.maquina_do_tempo(100, 98, 100.5, hist, 120, n=2000, semente=1)
        longe = self.d.maquina_do_tempo(100, 99.5, 105, hist, 120, n=2000, semente=1)
        self.assertAlmostEqual(perto["alvo"] + perto["stop"] + perto["nenhum"], 100, delta=0.2)
        self.assertGreater(perto["alvo"], longe["alvo"])
        self.assertEqual(perto["simulacoes"], 2000)


class PassoTests(Base):
    def _fonte(self, precos):
        def fonte(par, intervalo, limite, fim_ms=None):
            p = precos[par]
            if intervalo == "1m":
                return [{"t": 0, "o": p, "h": p, "l": p, "c": p, "v": 1, "fechada": True}] * 2
            vs = serie(120, base=p, tend=0, onda=0)
            return vs
        return fonte

    def test_modo_aprovar_cria_boleta_e_so_executa_no_sim(self):
        self.d.salvar_config({"ativo": True, "pares": ["BTCBRL"], "inicio": "00:00", "fim": "23:59"})
        s = {"estrategia": "rompimento", "entrada": 300_000.0, "stop": 299_000.0, "alvo": 302_000.0, "motivo": "teste"}
        with mock.patch.object(self.d, "sinal", return_value=s), \
                mock.patch.object(self.d, "_simular", return_value={"alvo": 41.0, "stop": 35.0, "nenhum": 24.0, "simulacoes": 10000}), \
                mock.patch.object(self.d, "_avisar_boleta"):
            self.d.passo(dt.datetime(2026, 12, 16, 12, 0), fonte=self._fonte({"BTCBRL": 300_000.0}))
        pend = self.d.boletas(pendentes=True)
        self.assertEqual(len(pend), 1)
        self.assertEqual(self.d.abertas(), [])                       # nada executado sem o seu SIM
        self.assertEqual(pend[0]["prob_alvo"], 41.0)
        with mock.patch.object(self.d, "velas", return_value=[{"c": 300_100.0}] * 2):
            self.d.responder_boleta(pend[0]["id"], True)
        ab = self.d.abertas()
        self.assertEqual(len(ab), 1)
        self.assertEqual(ab[0]["boleta_id"], pend[0]["id"])

    def test_sim_com_preco_longe_cancela(self):
        self.d.criar()
        c = self.d.config()
        b = self.d._criar_boleta.__wrapped__ if hasattr(self.d._criar_boleta, "__wrapped__") else None
        with mock.patch.object(self.d, "_avisar_boleta"):
            b = self.d._criar_boleta("BTCBRL", {"estrategia": "vwap", "motivo": "x", "entrada": 100.0, "stop": 99.0, "alvo": 102.0},
                                     10, {"alvo": 50, "stop": 30, "nenhum": 20, "simulacoes": 10}, c)
        with mock.patch.object(self.d, "velas", return_value=[{"c": 101.0}] * 2):
            with self.assertRaises(ValueError):
                self.d.responder_boleta(b["id"], True)
        self.assertEqual(self.d.boletas()[0]["status"], "cancelada")

    def test_stop_alvo_zero_a_zero_e_trava_do_dia(self):
        self.d.salvar_config({"ativo": False, "pares": ["BTCBRL"], "inicio": "00:00", "fim": "23:59", "modo": "automatico"})
        self.d.criar(10_000)
        s = {"estrategia": "vwap", "motivo": "x", "entrada": 100.0, "stop": 99.0, "alvo": 103.0}
        self.d._executar_compra("BTCBRL", s, 50)
        quando = dt.datetime(2026, 12, 16, 12, 0)
        # ganhou 1R: stop vai para o zero-a-zero
        self.d.passo(quando, fonte=self._fonte({"BTCBRL": 101.2}))
        self.assertGreater(self.d.abertas()[0]["stop"], 100.0)
        # volta: sai no zero-a-zero, quase sem perda
        self.d.passo(quando, fonte=self._fonte({"BTCBRL": 100.0}))
        self.assertEqual(self.d.abertas(), [])
        # uma perda grande trava o dia e zera
        self.d._executar_compra("BTCBRL", {**s, "stop": 50.0, "alvo": 200.0}, 60)
        self.d.passo(quando, fonte=self._fonte({"BTCBRL": 60.0}))
        self.assertTrue(self.d.estado()["travado"])
        self.assertEqual(self.d.abertas(), [])

    def test_fim_da_sessao_zera(self):
        self.d.salvar_config({"pares": ["BTCBRL"], "inicio": "08:00", "fim": "09:00"})
        self.d.criar(10_000)
        self.d._executar_compra("BTCBRL", {"estrategia": "vwap", "motivo": "x", "entrada": 100.0, "stop": 98.0, "alvo": 105.0}, 10)
        self.d.passo(dt.datetime(2026, 12, 16, 22, 0), fonte=self._fonte({"BTCBRL": 100.5}))
        self.assertEqual(self.d.abertas(), [])


class HumorTests(Base):
    def _op(self, resultado, estrategia="rompimento"):
        with self.d._con() as con:
            con.execute("INSERT INTO operacoes (dia, par, estrategia, status, resultado, entrada_em, preco_entrada, qtd, stop, "
                        "stop_inicial, alvo) VALUES (?, 'BTCBRL', ?, 'fechada', ?, 0, 1, 1, 1, 1, 1)", (self.d._hoje(), estrategia, resultado))

    def test_humor_reduz_risco_e_para_depois_de_3_perdas(self):
        self.d.criar()
        c = self.d.config()
        self.assertEqual(self.d.humor("rompimento", c)["humor"], "normal")
        self._op(-5)
        self.assertEqual(self.d.humor("rompimento", c)["humor"], "alerta")
        q = self.d.tamanho({"estrategia": "rompimento", "entrada": 100.0, "stop": 99.0}, 10_000, 10_000, c)
        self.assertAlmostEqual(q, 25.0)                      # metade do risco
        self._op(-5); self._op(-5)
        h = self.d.humor("rompimento", c)
        self.assertEqual(h["humor"], "perigo")
        self.assertEqual(h["derrotas"], 3)
        self.assertEqual(self.d.humor("vwap", c)["humor"], "normal")     # cada trader tem o seu placar
        self._op(8, "vwap"); self._op(8, "vwap")
        h = self.d.humor("vwap", c)
        self.assertEqual(h["humor"], "confiante")
        self.assertEqual(h["fator"], 1.0)                    # ganhar não aumenta a mão
        self.assertEqual(self.d._placar()["vitorias"], 2)


class BacktestPlanoTests(Base):
    def test_backtest_e_plano_com_analistas_falsos(self):
        self.d.salvar_config({"pares": ["BTCBRL"]})
        vs = serie(700, onda=0.006)
        r = self.d.backtest("BTCBRL", vs, self.d.config(), "rompimento")
        self.assertIn("operacoes", r)
        visto = {}
        def analistas(prompt):
            visto["p"] = prompt
            return {"por_par": {"BTCBRL": {"vwap": {"ligada": False}}}, "revisao": "Desliguei a VWAP no BTC.",
                    "evitar": [{"inicio": "16:00", "fim": "16:45", "motivo": "Fed"}]}
        c = self.d.plano_do_dia(analistas=analistas, fonte_hist=lambda par, dias: vs)
        self.assertIn("Teste nas velas", visto["p"])
        self.assertFalse(c["por_par"]["BTCBRL"]["vwap"]["ligada"])
        self.assertEqual(c["evitar"][0]["motivo"], "Fed")
        self.assertFalse(self.d.params(c, "BTCBRL", "vwap")["ligada"])
        self.assertTrue(self.d.params(c, "ETHBRL", "vwap")["ligada"])


if __name__ == "__main__":
    unittest.main()


class BinanceTests(unittest.TestCase):
    def test_451_tenta_o_endereco_so_de_dados(self):
        import urllib.error
        from haizen.trade import dados
        dados._BINANCE_OK["host"] = dados.BINANCE_HOSTS[1]          # como se tivesse começado pelo bloqueado
        chamadas = []
        def get(url, headers=None, timeout=20):
            chamadas.append(url)
            if "api.binance.com" in url:
                raise urllib.error.HTTPError(url, 451, "", {}, None)
            return [[0, "1", "2", "0.5", "1.5", "1", 0, "10"]]
        with mock.patch.object(dados, "_get", side_effect=get):
            self.assertEqual(dados.binance("/klines", {"symbol": "BTCBRL"})[0][4], "1.5")
            dados.binance("/klines", {"symbol": "BTCBRL"})
        self.assertIn("data-api.binance.vision", chamadas[1])
        self.assertIn("data-api.binance.vision", chamadas[2])            # lembra o que funcionou
        with mock.patch.object(dados, "_get", side_effect=urllib.error.HTTPError("u", 451, "", {}, None)):
            with self.assertRaisesRegex(dados.SemDados, "451"):
                dados.binance("/klines", {})

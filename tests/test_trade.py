import datetime as dt
import math
import os
import tempfile
import time
import unittest
from unittest import mock


def barras(n=63, inicio=20.0, passo=0.08, vol=2_000_000, onda=0.0):
    out, t0 = [], int(time.time()) - n * 86400
    for i in range(n):
        c = inicio + passo * i + onda * math.sin(i / 3)
        out.append({"t": t0 + i * 86400, "o": c * 0.995, "h": c * 1.01, "l": c * 0.99, "c": c, "v": vol})
    return out


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"JARVIS_DATA_DIR": self.tmp.name, "BRAPI_TOKEN": "x"})
        self.env.start()
        from core import data_paths
        self.dd = mock.patch.object(data_paths, "data_dir", return_value=self.tmp.name)
        self.dd.start()

    def tearDown(self):
        self.dd.stop()
        self.env.stop()
        self.tmp.cleanup()


class DadosTests(Base):
    def test_historico_brapi_ajustado_e_cache_do_dia(self):
        from haizen.trade import dados
        resp = {"results": [{"data": {"historicalDataPrice": [
            {"date": 100, "open": 10, "high": 11, "low": 9, "close": 10, "volume": 5, "adjustedClose": 9},
            {"date": 200, "open": 10, "high": 12, "low": 10, "close": 11, "volume": 6, "adjustedClose": 11}]}}]}
        with mock.patch.object(dados, "_get", return_value=resp) as get:
            b = dados.historico("WEGE3")
            dados.historico("WEGE3")
        self.assertEqual(get.call_count, 1)                    # 2ª vez veio do cache
        self.assertAlmostEqual(b[0]["h"], 11 * 0.9)            # máxima ajustada pela mesma proporção
        self.assertEqual(dados.uso_brapi()["usadas"], 1)

    def test_cripto_vem_da_binance_sem_gastar_brapi(self):
        from haizen.trade import dados
        linha = [1_700_000_000_000, "1", "2", "0.5", "1.5", "10", 0, "15"]
        with mock.patch.object(dados, "_get", return_value=[linha] * 30) as get:
            b = dados.historico("BTCBRL")
        self.assertIn("binance", get.call_args[0][0])
        self.assertEqual(b[-1]["c"], 1.5)
        self.assertEqual(dados.uso_brapi()["usadas"], 0)

    def test_teto_mensal_usa_o_guardado(self):
        from haizen.trade import dados
        dados._gravar("contador.json", {"mes": dados._mes(), "usadas": dados.TETO_MENSAL})
        dados._gravar("historico.json", {"VALE3": {"dia": "2000-01-01", "barras": [{"t": 1, "c": 5}]}})
        with mock.patch.object(dados, "_get") as get:
            self.assertEqual(dados.historico("VALE3")[0]["c"], 5)
        get.assert_not_called()

    def test_sem_token_so_os_liberados(self):
        from haizen.trade import dados
        with mock.patch.dict(os.environ, {"BRAPI_TOKEN": ""}), mock.patch.object(dados, "_get") as get:
            with self.assertRaises(dados.SemDados):
                dados.historico("WEGE3")
            get.assert_not_called()


class IndicadoresRiscoTests(Base):
    def test_resumo_e_sinal_de_rompimento(self):
        from haizen.trade import indicadores
        b = barras()
        b[-1] = {**b[-1], "c": b[-2]["h"] * 1.03, "h": b[-2]["h"] * 1.04, "v": 4_000_000}
        r = indicadores.resumo(b)
        self.assertTrue(r["ok"])
        self.assertIn("rompimento de 20 dias com volume", indicadores.sinais(r))

    def test_risco_dimensiona_pelo_stop_e_veta_ruins(self):
        from haizen.trade import risco
        est = {"patrimonio": 100_000, "caixa": 100_000, "posicoes": [], "pendentes": [], "resultado_mes_pct": 0}
        ind = {"preco": 20, "atr14": 0.5, "volume_fin_medio": 50_000_000}
        r = risco.regras()
        ok = risco.avaliar({"ticker": "WEGE3", "classe": "acao", "entrada": 20, "stop": 19, "alvo": 22}, est, ind, r)
        self.assertTrue(ok["ok"], ok["motivos"])
        self.assertEqual(ok["qtd"], 1000)                       # 1% de 100 mil / R$ 1 de risco
        ruim = risco.avaliar({"ticker": "WEGE3", "classe": "acao", "entrada": 20, "stop": 19.9, "alvo": 20.1}, est, ind, r)
        self.assertFalse(ruim["ok"])
        self.assertTrue(any("ATR" in m for m in ruim["motivos"]))
        self.assertTrue(any("retorno/risco" in m for m in ruim["motivos"]))

    def test_teto_de_cripto_limita_o_tamanho(self):
        from haizen.trade import risco
        est = {"patrimonio": 100_000, "caixa": 100_000, "posicoes": [], "pendentes": [], "resultado_mes_pct": 0}
        v = risco.avaliar({"ticker": "BTCBRL", "classe": "cripto", "entrada": 500_000, "stop": 470_000, "alvo": 560_000},
                          est, {"preco": 500_000, "atr14": 10_000}, risco.regras())
        self.assertTrue(v["ok"], v["motivos"])
        self.assertLessEqual(v["valor"], 10_000.01)

    def test_perda_do_mes_trava_entradas(self):
        from haizen.trade import risco
        est = {"patrimonio": 100_000, "caixa": 100_000, "posicoes": [], "pendentes": [], "resultado_mes_pct": -7}
        v = risco.avaliar({"ticker": "WEGE3", "classe": "acao", "entrada": 20, "stop": 19, "alvo": 22}, est,
                          {"preco": 20, "atr14": 0.5, "volume_fin_medio": 5e7}, risco.regras())
        self.assertFalse(v["ok"])


class CarteiraTests(Base):
    def test_ordem_executa_no_limite_e_stop_fecha_com_perda(self):
        from haizen.trade import carteira
        carteira.criar(100_000)
        iid = carteira.registrar_ideia("r", {"ticker": "WEGE3", "classe": "acao", "entrada": 20, "stop": 19, "alvo": 22},
                                       {"ok": True, "motivos": [], "qtd": 100})
        carteira.enviar_compra(iid, {"ticker": "WEGE3", "classe": "acao", "entrada": 20, "stop": 19, "alvo": 22}, 100)
        aberto = mock.patch.object(carteira, "_mercado_aberto", return_value=True)
        with aberto, mock.patch.object(carteira, "preco_atual", return_value=19.95):
            ev = carteira.conferir()
        self.assertTrue(any("Comprou" in e for e in ev))
        self.assertEqual(len(carteira.posicoes()), 1)
        with aberto, mock.patch.object(carteira, "preco_atual", return_value=18.7):
            ev = carteira.conferir()
        self.assertTrue(any("Stop" in e for e in ev))
        e = carteira.estado()
        self.assertLess(e["patrimonio"], 100_000)
        self.assertEqual(carteira.estatisticas()["operacoes"], 1)

    def test_stop_so_sobe(self):
        from haizen.trade import carteira
        carteira.criar(100_000)
        with carteira._con() as con:
            con.execute("INSERT INTO posicoes (ticker, classe, qtd, preco, stop, alvo, aberta_em, ultimo) "
                        "VALUES ('X', 'acao', 10, 20, 19, 25, 0, 21)")
        self.assertIn("não desce", carteira.ajustar(1, stop=18))
        self.assertIn("subiu", carteira.ajustar(1, stop=19.5))


class RodadaTests(Base):
    def test_rodada_completa_com_analistas_falsos(self):
        import haizen.trade as trade
        from haizen.trade import dados
        b = barras()
        b[-1] = {**b[-1], "c": b[-2]["h"] * 1.03, "h": b[-2]["h"] * 1.04, "v": 4_000_000}
        preco = b[-1]["c"]
        trade.salvar_config({"lista": ["WEGE3", "ABCD3"]})
        def hist(t, forcar=False):
            if t == "ABCD3":
                raise dados.SemDados("sem")
            return b
        visto = {}
        def analistas(prompt):
            visto["prompt"] = prompt
            return {"mercado": "ok", "ideias": [
                {"ticker": "WEGE3", "entrada": round(preco, 2), "stop": round(preco * 0.95, 2), "alvo": round(preco * 1.12, 2),
                 "tese": "rompeu", "contra": "pode falhar", "confianca": "media"},
                {"ticker": "WEGE3", "entrada": round(preco, 2), "stop": round(preco * 0.5, 2), "alvo": round(preco * 2, 2)}],
                "carteira": [], "relatorio": "ok"}
        with mock.patch.object(dados, "historico", side_effect=hist), \
                mock.patch.object(dados, "cotacao", side_effect=dados.SemDados("x")), \
                mock.patch.object(dados, "juros", return_value={"selic": 15, "cdi_ano": 14.9}):
            r = trade.rodada(analistas=analistas)
        self.assertIn("WEGE3", visto["prompt"])
        self.assertEqual(len(r["aprovadas"]), 1)
        self.assertEqual(len(r["vetadas"]), 1)                 # a 2ª: stop longe e "já existe ordem pendente"
        self.assertIn("ABCD3", r["relatorio"])                 # sem dados aparece no relatório
        self.assertIn("simulada", r["relatorio"])
        from haizen.trade import carteira
        self.assertEqual(len(carteira.pendentes()), 1)
        self.assertEqual(trade.ESTADO["fase"], "")

    def test_json_da_resposta_tolera_texto_em_volta(self):
        import haizen.trade as trade
        self.assertEqual(trade._json_da_resposta('bla\n```json\n{"ideias": []}\n```')["ideias"], [])

    def test_equipe_no_predio(self):
        import haizen.trade as trade
        trade.ESTADO["fase"] = "analise"
        try:
            eq = {m["nome"]: m for m in trade.equipe()}
        finally:
            trade.ESTADO["fase"] = ""
        self.assertEqual(eq["tecnico"]["estado"], "trabalhando")
        self.assertEqual(eq["risco"]["estado"], "na_fila")

    def test_hora_de_rodar_so_dia_util_depois_do_horario(self):
        import haizen.trade as trade
        self.assertTrue(trade.hora_de_rodar(dt.datetime(2026, 12, 16, 18, 45)))      # quarta
        self.assertFalse(trade.hora_de_rodar(dt.datetime(2026, 12, 16, 17, 0)))
        self.assertFalse(trade.hora_de_rodar(dt.datetime(2026, 12, 19, 19, 0)))      # sábado


if __name__ == "__main__":
    unittest.main()

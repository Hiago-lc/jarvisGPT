"""O que o Atlas faz no Meta sem o Claude: aplicar o caso padrão, ler os números e os atalhos do chat."""
import datetime as dt
import json
import os
import tempfile
import unittest
import urllib.parse
from pathlib import Path
from unittest.mock import patch


class Meta:
    """Um Meta de mentira: guarda objetos, aceita GET/POST e falha quando mandam."""
    def __init__(self):
        self.obj, self.posts, self.falhas, self.n = {}, [], [], 900

    def http(self, metodo, url, dados=None, cab=None, timeout=0):
        from haizen.trafego import envio
        u = urllib.parse.urlparse(url)
        caminho = u.path.split("/", 2)[2]
        if metodo == "GET":
            if caminho.endswith("/ads"):
                return {"data": [{"id": k, **o} for k, o in self.obj.items() if o.get("adset_id") == caminho[:-4]]}
            if caminho not in self.obj:
                raise envio.ErroEnvio("Object does not exist")
            return {"id": caminho, **self.obj[caminho]}
        p = dict(urllib.parse.parse_qsl(dados.decode()))
        p.pop("access_token")
        self.posts.append((caminho, p))
        falha = self.falhas.pop(0) if self.falhas else None
        if isinstance(falha, Exception) and not getattr(falha, "gravou", False):
            raise falha
        if "/" in caminho:
            self.n += 1
            oid = str(self.n)
            if caminho.endswith("/ads"):
                self.obj[oid] = {"name": p["name"], "status": p["status"], "adset_id": p["adset_id"], "account_id": "1",
                                 "creative": {"id": json.loads(p["creative"])["creative_id"]}}
            r = {"id": oid}
        else:
            self.obj[caminho].update(p)
            r = {"success": True}
        if falha:
            raise falha
        return r


class DiretoTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.base = Path(self.dir.name)
        from haizen import store, trafego
        from haizen.trafego import direto, envio
        self.t, self.d, self.envio, self.m = trafego, direto, envio, Meta()
        self.claude = []

        def falso(args, prompt, *a, **k):
            self.claude.append(prompt)
            return '{"ok": true, "detalhe": "feito pelo gestor"}'
        self.ps = [patch.dict(os.environ, {"JARVIS_DATA_DIR": str(self.base / "d"), "HAIZEN_DB": str(self.base / "h.db"), "HAIZEN_TRAFEGO_DIRETO": "1"}),
                   patch("haizen.executor._rodar_claude", side_effect=falso), patch.object(envio, "token", return_value="EAA" + "x" * 120),
                   patch.object(envio, "_http", side_effect=self.m.http), patch.object(direto, "PAUSA_CONFERIR", 0)]
        for p in self.ps:
            p.start()
        with store.conexao() as con:
            con.execute("INSERT INTO trafego_contas(id, nome, moeda) VALUES('act_1','Sol','BRL')")
        self.m.obj["300"] = {"name": "Conjunto Praia", "account_id": "1", "status": "ACTIVE", "effective_status": "ACTIVE", "daily_budget": "5000"}

    def tearDown(self):
        for p in reversed(self.ps):
            p.stop()
        self.dir.cleanup()

    def _propor(self, tipo, **k):
        return self.t.propor("act_1", tipo, k.pop("nome", "Conjunto Praia"), "m", k.pop("nivel", "conjunto"), k.pop("alvo", "300"), **k)

    def _aprovar(self, a, **k):
        return self.t.aprovar(a["id"], em_segundo_plano=False, **k)

    def test_pausar_reativar_e_orcamento_sem_claude(self):
        r = self._aprovar(self._propor("pausar"))
        self.assertEqual((r["status"], self.m.obj["300"]["status"]), ("aplicada", "PAUSED"))
        self.assertIn("sem usar o Claude", r["resultado"])
        self.m.obj["300"]["effective_status"] = "CAMPAIGN_PAUSED"
        self.assertIn("campanha acima dele está em pausa", self._aprovar(self._propor("reativar"))["resultado"])
        r = self._aprovar(self._propor("orcamento", de="R$ 50,00", para="60"))
        self.assertEqual((r["status"], self.m.obj["300"]["daily_budget"]), ("aplicada", "6000"))
        self.assertEqual(self.claude, [])

    def test_orcamento_que_mudou_depois_nao_e_alterado(self):
        r = self._aprovar(self._propor("orcamento", de="40", para="60"))
        self.assertEqual(r["status"], "falhou")
        self.assertIn("50,00", r["resultado"])
        self.assertEqual((self.m.posts, self.claude), ([], []))
        self.assertEqual(self._aprovar(r, nota="pode mudar mesmo assim")["resultado"], "feito pelo gestor")   # a sua resposta vai ao gestor

    def test_outra_conta_ou_apagado_nao_mexe_e_nome_diferente_vai_ao_gestor(self):
        self.m.obj["301"] = {**self.m.obj["300"], "account_id": "9"}
        self.assertIn("não é da conta", self._aprovar(self._propor("pausar", alvo="301"))["resultado"])
        self.m.obj["302"] = {**self.m.obj["300"], "effective_status": "ARCHIVED"}
        self.assertEqual(self._aprovar(self._propor("pausar", alvo="302"))["status"], "falhou")
        self.assertEqual(self.claude, [])
        self._aprovar(self._propor("pausar", nome="Remarketing"))
        self.assertEqual((len(self.claude), self.m.posts), (1, []))

    def test_valores(self):
        for t, v in {"R$ 1.250,50": 1250.5, "1.200": 1200, "50.5": 50.5, "60/dia": 60, "R$ 80 por dia": 80, "50 a 60": None, "+20%": None, "": None,
                     "R$ 1,200.00": None}.items():
            self.assertEqual(self.d.reais(t), v, t)

    def test_orcamento_na_campanha_vai_ao_gestor(self):
        self.m.obj["300"].pop("daily_budget")
        self._aprovar(self._propor("orcamento", de="50", para="60"))
        self.assertEqual((len(self.claude), self.m.posts), (1, []))

    def test_resposta_perdida_e_confirmada_pela_releitura(self):
        e = TimeoutError()
        e.gravou = True
        self.m.falhas = [e]
        self.assertEqual(self._aprovar(self._propor("pausar"))["status"], "aplicada")

    def test_meta_recusou(self):
        self.m.falhas = [self.envio.ErroEnvio("orçamento abaixo do mínimo")]
        r = self._aprovar(self._propor("orcamento", de="50", para="1"))
        self.assertEqual(r["status"], "falhou")
        self.assertIn("abaixo do mínimo", r["resultado"])
        self.assertEqual(self.claude, [])

    def _criativos(self, n=2, destino="https://sol.com/pacotes", cta="LEARN_MORE", **extra):
        from haizen import store
        pecas = [{"arquivo": str(self.base / f"{i}.png"), "texto_principal": f"Texto {i}", "titulo": "Praia", "cta": cta, "image_hash": f"H{i}"} for i in range(n)]
        for p in pecas:
            Path(p["arquivo"]).write_bytes(b"x")
        det = {"page_id": "77", "destino": destino, "cta": cta, "pecas": pecas, **extra}
        with store.conexao() as con:
            i = con.execute("INSERT INTO trafego_acoes(conta_id, criado_em, atualizado_em, tipo, nivel, alvo_id, alvo_nome, detalhes) VALUES('act_1',1,1,"
                            "'subir_criativo','conjunto','300','Conjunto Praia',?)", (json.dumps(det),)).lastrowid
        return self.t.acao(i)

    def test_sobe_criativos_pausados(self):
        r = self._aprovar(self._criativos())
        self.assertEqual(r["status"], "aplicada", r["resultado"])
        ads = [o for o in self.m.obj.values() if o.get("adset_id") == "300"]
        self.assertEqual([(o["name"], o["status"]) for o in ads], [("0.png", "PAUSED"), ("1.png", "PAUSED")])
        spec = json.loads(self.m.posts[0][1]["object_story_spec"])
        self.assertEqual(spec, {"page_id": "77", "link_data": {"link": "https://sol.com/pacotes", "message": "Texto 0", "name": "Praia", "image_hash": "H0",
                                                               "call_to_action": {"type": "LEARN_MORE", "value": {"link": "https://sol.com/pacotes"}}}})
        self.assertEqual(self.claude, [])

    def test_ativa_so_quando_escolhido(self):
        self._aprovar(self._criativos(1), ativar=True)
        self.assertEqual([o["status"] for o in self.m.obj.values() if o.get("adset_id")], ["ACTIVE"])

    def test_parou_no_meio_e_continua_sem_duplicar(self):
        perdeu = TimeoutError("caiu")
        perdeu.gravou = True                                    # o Meta criou o anúncio, mas a resposta não chegou
        self.m.falhas = [None, None, None, perdeu]
        a = self._criativos()
        r = self._aprovar(a)
        self.assertEqual(r["status"], "falhou")
        self.assertIn("0.png", r["resultado"])
        r = self._aprovar(a)
        self.assertEqual(r["status"], "aplicada", r["resultado"])
        self.assertEqual(len([o for o in self.m.obj.values() if o.get("adset_id") == "300"]), 2)
        self.assertEqual(self.claude, [])

    def test_editar_texto_de_peca_ja_criada_nao_duplica(self):
        self.m.falhas = [None, None, self.envio.ErroEnvio("título proibido")]
        a = self._criativos()
        self.assertEqual(self._aprovar(a)["status"], "falhou")
        pecas = json.loads(self.t.acao(a["id"])["detalhes"])["pecas"]
        novas = [{"arquivo": p["arquivo"], "texto_principal": "Outro", "titulo": "Praia", "cta": "LEARN_MORE"} for p in pecas]
        self.t.editar(a["id"], {"detalhes": {"pecas": novas}})
        n = len(self.m.posts)
        r = self._aprovar(a)
        self.assertEqual((r["status"], len(self.m.posts)), ("falhou", n))
        self.assertIn("texto antigo", r["resultado"])

    def test_recusa_na_primeira_peca_passa_ao_gestor(self):
        self.m.falhas = [self.envio.ErroEnvio("formato inválido")]
        r = self._aprovar(self._criativos())
        self.assertEqual((r["resultado"], len(self.claude)), ("feito pelo gestor", 1))
        self.assertEqual([o for o in self.m.obj.values() if o.get("adset_id")], [])

    def test_fora_do_padrao_vai_ao_gestor_sem_mexer(self):
        casos = [({"destino": "WhatsApp"}, {}), ({"cta": "INVENTADO"}, {}), ({}, {"promoted_object": {"product_set_id": "5"}}),
                 ({}, {"destination_type": "ON_AD"}), ({}, {"destination_type": "WHATSAPP"}), ({}, {"is_dynamic_creative": True})]
        for i, (k, conj) in enumerate(casos, 1):
            base = dict(self.m.obj["300"])
            self.m.obj["300"].update(conj)
            self._aprovar(self._criativos(1, **k))
            self.assertEqual((len(self.claude), self.m.posts), (i, []), (k, conj))
            self.m.obj["300"] = base

    def test_whatsapp_com_anuncio_igual_no_conjunto(self):
        self.m.obj["300"]["destination_type"] = "WHATSAPP"
        self.m.obj["500"] = {"name": "velho", "status": "ACTIVE", "adset_id": "300", "creative": {"id": "1", "object_story_spec": {
            "page_id": "77", "instagram_user_id": "88", "link_data": {"call_to_action": {"type": "WHATSAPP_MESSAGE"}}}}}
        r = self._aprovar(self._criativos(1, destino="WhatsApp", cta="WHATSAPP_MESSAGE"))
        self.assertEqual(r["status"], "aplicada", r["resultado"])
        spec = json.loads(self.m.posts[0][1]["object_story_spec"])
        self.assertEqual((spec["instagram_user_id"], spec["link_data"]["call_to_action"]),
                         ("88", {"type": "WHATSAPP_MESSAGE", "value": {"app_destination": "WHATSAPP"}}))


class ColetaTests(unittest.TestCase):
    HOJE = dt.date(2026, 12, 22)

    def _linhas(self, nivel):
        a = [{"action_type": "purchase", "value": "4"}, {"action_type": "video_view", "value": "300"}]
        base = {"spend": "100", "impressions": "1000", "reach": "800", "inline_link_clicks": "20", "actions": a}
        faixas = [("2026-12-21", "2026-12-21"), ("2026-12-15", "2026-12-21"), ("2026-12-08", "2026-12-14"), ("2026-11-22", "2026-12-21")]
        return [{**base, "date_start": i, "date_stop": f, **({f"{nivel}_id": "10"} if nivel else {})} for i, f in faixas]

    def _get(self, caminho, **p):
        if caminho.endswith("/insights"):
            return self._linhas(p.get("level") or "")
        vivo = {"id": "10", "name": "Vivo", "effective_status": "ACTIVE", "daily_budget": "5000", "updated_time": "2026-01-01"}
        return [vivo, {"id": "11", "name": "Velho", "effective_status": "PAUSED", "updated_time": "2026-01-01"}]

    def test_numeros_por_periodo(self):
        from haizen.trafego import coleta
        with patch("haizen.indicadores._meta_get", side_effect=self._get):
            d = coleta.conta({"id": "act_1", "moeda": "BRL", "objetivo": "vendas"}, self.HOJE)
        self.assertEqual(d["resultado_principal"], "Compras")
        self.assertEqual(set(d["conta"]), {"ontem", "7d", "7d_anteriores", "30d"})
        self.assertEqual([c["nome"] for c in d["campanhas"]], ["Vivo"])
        x = d["anuncios"][0]
        self.assertEqual((x["orcamento_diario"], x["numeros"]["7d"]["custo_resultado"], x["numeros"]["7d"]["taxa_gancho_pct"]), (50, 25, 30))

    def test_conta_enorme_cabe(self):
        from haizen.trafego import coleta
        with patch("haizen.indicadores._meta_get", side_effect=lambda c, **p: self._linhas(p.get("level") or "") if c.endswith("insights") else
                   [{"id": str(i), "name": "x" * 200, "effective_status": "ACTIVE"} for i in range(900)]):
            d = coleta.conta({"id": "act_1"}, self.HOJE)
        self.assertLessEqual(len(json.dumps(d, ensure_ascii=False)), coleta.LIMITE)
        self.assertIn("anuncios", d["fora_da_lista"])
        self.assertEqual(d["anuncios"][0]["id"], "10")                  # quem gasta fica

    def test_prompt_com_e_sem_dados(self):
        from haizen import trafego
        c = {"id": "act_1", "nome": "Sol"}
        with patch.object(trafego, "_historico", return_value=""):
            com, sem = trafego.prompt_analise(c, self.HOJE, {"conta": {"7d": 1}}), trafego.prompt_analise(c, self.HOJE)
        self.assertIn("JÁ FORAM LIDOS", com)
        self.assertNotIn("ads_get_field_context", com)
        self.assertIn("ads_get_field_context", sem)

    def test_mensal_numeros_do_atlas_textos_do_claude(self):
        from haizen import trafego
        from haizen.trafego import coleta, mensal
        n = {"nome_resultado": "leads", "kpis": {"investimento": 100}, "anterior": {}, "campanhas": [], "melhores": []}
        resp = json.dumps({"resumo": "Bom mês", "kpis": {"investimento": 999}, "proximos_passos": ["x"]})
        c = {"id": "act_1", "nome": "Sol"}
        with patch.object(coleta, "mes", return_value=n), patch.object(trafego, "_claude", return_value=resp):
            d = mensal.coletar(c, "2026-11")
        self.assertEqual((d["kpis"]["investimento"], d["resumo"]), (100, "Bom mês"))
        self.assertIn("Bom mês", mensal.html_relatorio(c, "2026-11", d))
        with patch.object(coleta, "mes", side_effect=RuntimeError("fora")), patch.object(trafego, "_claude", return_value=resp) as cl:
            self.assertEqual(mensal.coletar(c, "2026-11")["kpis"]["investimento"], 999)
        self.assertIn("ads_get_ad_entities", ",".join(cl.call_args[0][1]))


class AtalhosSegurosTests(unittest.TestCase):
    def setUp(self):
        from haizen.central import atalhos
        self.a = atalhos
        self.ps = [patch.object(atalhos, "agenda_direta", return_value="Você tem 1 compromisso"),
                   patch.object(atalhos, "registro_direto", return_value=("Registrei", True)),
                   patch.object(atalhos, "_cliente_na_frase", side_effect=lambda t: {"nome": "Sol"} if "Sol" in t else None)]
        for p in self.ps:
            p.start()

    def tearDown(self):
        for p in self.ps:
            p.stop()

    def test_resolve(self):
        for t in ("o que tenho na agenda hoje?", "Atlas, quais são meus compromissos amanhã?", "minha agenda da semana", "me mostra a agenda de amanhã",
                  "registre a despesa de R$ 80, descrição Adobe, vencimento hoje", "lance a receita de R$ 600 da Sol, descrição Site, vencimento 10/11"):
            self.assertIsNotNone(self.a.direto_seguro(t), t)

    def test_na_duvida_e_do_claude(self):
        for t in ("o que tenho na agenda sexta?", "minha agenda dia 28", "o que tenho na agenda hoje e me manda no WhatsApp", "faz um post para a agenda da semana",
                  "marque reunião amanhã às 10", "quantas reuniões tive mês passado", "registre a receita de R$ 600, descrição Site",
                  "registre a despesa de R$ 80 mensal, descrição Adobe", "registre a receita de R$ 600 da Sol em 3x, descrição Site",
                  "registre a conta a receber de R$ 600 da Sol, descrição Site", "registre o pagamento de R$ 600 da Sol, descrição Site",
                  "registre a despesa de R$ 80, descrição Adobe e avise o cliente", "registre a despesa de R$ 80, descrição A, e a de R$ 90, descrição B",
                  "quanto foi a despesa de R$ 80?", "crie uma campanha de R$ 50 por dia"):
            self.assertIsNone(self.a.direto_seguro(t), t)

    def test_conversa_sem_buraco_para_o_claude(self):
        from haizen.central import cerebro
        cerebro._SEM_O_CLAUDE.clear()
        with patch.object(cerebro, "_guardar"), patch.object(cerebro, "confirmacao_pendente", return_value=None), \
                patch("haizen.central.claude_cerebro.responder", side_effect=[RuntimeError("caiu"), {"resposta": "ok", "acoes": []},
                                                                              {"resposta": "ok", "acoes": []}]) as r:
            self.assertEqual(cerebro._pelo_claude("o que tenho na agenda hoje?", False)["cerebro"], "direto")
            r.assert_not_called()
            self.assertIsNone(cerebro._pelo_claude("muda o primeiro para as 15h", False))
            cerebro._pelo_claude("muda o primeiro para as 15h", False)
            self.assertIn("Você tem 1 compromisso", r.call_args[0][0])      # não se perdeu na falha
            cerebro._pelo_claude("obrigado", False)
            self.assertEqual(r.call_args[0][0], "obrigado")


if __name__ == "__main__":
    unittest.main()

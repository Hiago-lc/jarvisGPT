"""Google Ads: OAuth no PC, contas pela MCC, métricas, propostas validadas e aplicação só com aprovação."""
import datetime as dt
import json
import os
import tempfile
import unittest
import urllib.parse
from pathlib import Path
from unittest.mock import patch

HOJE = dt.date(2026, 11, 10)


def _met(custo, cliques, conv, valor=0, imp=1000):
    return {"costMicros": str(int(custo * 1_000_000)), "clicks": str(cliques), "conversions": conv,
            "conversionsValue": valor, "impressions": str(imp)}


class GoogleAdsTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        b = Path(self.dir.name)
        self.env = patch.dict(os.environ, {"JARVIS_DATA_DIR": str(b / "d"), "HAIZEN_DB": str(b / "h.db"),
                                           "HAIZEN_NOTIFICAR_WINDOWS": "0", "JARVIS_CEREBRO": "local",
                                           "HAIZEN_GADS_API": ""})
        self.env.start()
        (b / "d").mkdir()
        from haizen import googleads
        from haizen.googleads import api
        self.ga, self.api = googleads, api
        self.chamadas = []
        self.versao_off = "v25"

        def http(metodo, url, dados=None, cab=None, timeout=60):
            self.chamadas.append((metodo, url, dados, cab or {}))
            if url.startswith("https://oauth2.googleapis.com/token"):
                f = dict(urllib.parse.parse_qsl(dados.decode()))
                if f["grant_type"] == "authorization_code":
                    assert f["code_verifier"]
                    return {"access_token": "AT1", "refresh_token": "RT1", "expires_in": 3599}
                return {"access_token": "AT2", "expires_in": 3599}
            if f"/{self.versao_off}/" in url:
                raise api.ErroGoogleAds("HTTP 404")
            if url.endswith("customers:listAccessibleCustomers"):
                return {"resourceNames": ["customers/1112223333"]}
            corpo = json.loads(dados or b"{}")
            q = corpo.get("query", "")
            if q and getattr(self, "consulta", None) and self.consulta(q) is not None:
                return {"results": self.consulta(q)}
            if getattr(self, "recusa", None) and url.endswith(self.recusa):
                raise api.ErroGoogleAds("IMMUTABLE_FIELD: Field cannot be modified by 'UPDATE' operation.")
            if "FROM customer_client" in q:
                return {"results": [
                    {"customerClient": {"id": "1112223333", "descriptiveName": "HAIZEN MCC", "manager": True, "status": "ENABLED"}},
                    {"customerClient": {"id": "4445556666", "descriptiveName": "Loja Exemplo", "manager": False,
                                        "status": "ENABLED", "currencyCode": "BRL"}}]}
            if "FROM campaign WHERE" in q and "campaign_budget.amount_micros" in q:
                return {"results": [
                    {"campaign": {"id": "11", "name": "Search Marca", "status": "ENABLED", "advertisingChannelType": "SEARCH"},
                     "campaignBudget": {"amountMicros": "100000000", "resourceName": "customers/4445556666/campaignBudgets/91"},
                     "metrics": {**_met(2400, 800, 60, 12000), "searchBudgetLostImpressionShare": 0.22}},
                    {"campaign": {"id": "12", "name": "PMax", "status": "ENABLED", "advertisingChannelType": "PERFORMANCE_MAX"},
                     "campaignBudget": {"amountMicros": "50000000", "resourceName": "customers/4445556666/campaignBudgets/92",
                                        "explicitlyShared": True},
                     "metrics": _met(1500, 300, 5)}]}
            if "FROM campaign WHERE" in q:
                return {"results": [{"campaign": {"id": "11"}, "metrics": _met(2000, 700, 40, 9000)}]}
            if "segments.date," in q:
                return {"results": [{"segments": {"date": (HOJE - dt.timedelta(days=1)).isoformat()}, "metrics": _met(130, 40, 3)}]}
            if "FROM customer WHERE" in q:
                return {"results": [{"metrics": _met(900, 300, 20)}]}
            if "FROM keyword_view" in q:
                return {"results": [{"adGroupCriterion": {"resourceName": "customers/4445556666/adGroupCriteria/5~7",
                                                          "keyword": {"text": "loja exemplo", "matchType": "PHRASE"},
                                                          "status": "ENABLED", "qualityInfo": {"qualityScore": 3}},
                                     "campaign": {"id": "11", "name": "Search Marca"}, "adGroup": {"name": "G1"},
                                     "metrics": _met(300, 90, 0)}]}
            if "FROM search_term_view" in q:
                return {"results": [
                    {"searchTermView": {"searchTerm": "vagas emprego loja"}, "campaign": {"id": "11", "name": "Search Marca"},
                     "metrics": _met(120, 50, 0)},
                    {"searchTermView": {"searchTerm": "comprar loja exemplo"}, "campaign": {"id": "11", "name": "Search Marca"},
                     "metrics": _met(200, 70, 9)}]}
            if "FROM ad_group_ad" in q:
                return {"results": getattr(self, "ads", [])}
            if url.endswith("geoTargetConstants:suggest"):
                return {"geoTargetConstantSuggestions": [
                    {"searchTerm": "São Paulo", "geoTargetConstant": {"resourceName": "geoTargetConstants/1001773",
                                                                       "name": "São Paulo", "status": "ENABLED"}}]}
            if url.endswith("googleAds:mutate"):
                return {"mutateOperationResponses": [{"campaignBudgetResult": {}},
                                                     {"campaignResult": {"resourceName": "customers/4445556666/campaigns/77"}}]}
            if url.endswith(":mutate"):
                return {"results": [{"resourceName": "ok"}]}
            return {}
        self.p = patch.object(api, "_http", side_effect=http)
        self.p.start()
        self.respostas = []

        def claude(args, prompt, pasta, timeout, env=None, **kw):
            self.prompt = (prompt, kw)
            return self.respostas.pop(0)
        self.pc = patch("haizen.executor._rodar_claude", side_effect=claude)
        self.pc.start()

    def tearDown(self):
        self.pc.stop()
        self.p.stop()
        self.env.stop()
        self.dir.cleanup()

    def _conectar(self):
        self.ga.salvar_config({"client_id": json.dumps({"installed": {"client_id": "123-abc.apps.googleusercontent.com",
                                                                       "client_secret": "GOCSPX-segredo123"}})})
        url = self.api.url_autorizacao("http://127.0.0.1:8765/oauth/google-ads")
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))
        self.assertEqual((q["scope"], q["code_challenge_method"], q["access_type"]),
                         ("https://www.googleapis.com/auth/adwords https://www.googleapis.com/auth/youtube.upload", "S256", "offline"))
        with self.assertRaises(ValueError):
            self.api.concluir("state-errado", "code")
        self.api.concluir(q["state"], "CODE")
        self.assertTrue(self.api.conectado())
        self.ga.sincronizar_contas()
        return self.ga.editar_conta("4445556666", {"ativo": True, "meta_cpa": "45"})

    def _com_anuncio(self, tipo="RESPONSIVE_SEARCH_AD"):
        self.ga.sincronizar_contas()
        self.rec = "customers/4445556666/adGroupAds/5~9"
        self.ads = [{"adGroupAd": {"resourceName": self.rec, "status": "ENABLED", "ad": {"id": "9", "type": tipo, "finalUrls": ["https://loja.com/a"],
                     "responsiveSearchAd": {"headlines": [{"text": "Loja Exemplo", "pinnedField": "HEADLINE_1"}, {"text": "Compre Já"}, {"text": "Frete Rápido"}],
                                            "descriptions": [{"text": "Descrição um."}, {"text": "Descrição dois."}], "path1": "loja"}}},
                     "campaign": {"id": "11", "name": "Search Marca", "status": "ENABLED"}, "adGroup": {"name": "G1"}}]

    def _enviados(self):
        return [(u, json.loads(d)["operations"]) for _m, u, d, _c in self.chamadas if u.endswith("/ads:mutate") and not json.loads(d).get("validateOnly")]

    def test_troca_textos_so_depois_do_ok_e_mantem_o_fixado(self):
        self._conectar()
        self._com_anuncio()
        self.assertEqual(self.ga.anuncios("4445556666")["anuncios"][0]["titulos"][0], "Loja Exemplo")
        a = self.ga.propor("4445556666", "editar_anuncio", "Textos novos",
                           detalhes={"recurso": self.rec, "titulos": ["Loja Exemplo", "Parcele em 10x", "Envio Imediato"]})
        self.assertEqual(self._enviados(), [])
        self.assertEqual(a["detalhes"]["antes"]["titulos"][1], "Compre Já")
        self.assertEqual(a["detalhes"]["campanha_nome"], "Search Marca")
        r = self.ga.aprovar(a["id"])
        self.assertEqual(r["status"], "aplicada", r["resultado"])
        [(url, [op])] = self._enviados()
        self.assertEqual(op["update"]["resourceName"], "customers/4445556666/ads/9")
        self.assertEqual(op["updateMask"], "responsiveSearchAd.headlines")          # descrição e link nem vão
        self.assertEqual(op["update"]["responsiveSearchAd"], {"headlines": [{"text": "Loja Exemplo", "pinnedField": "HEADLINE_1"},
                                                                           {"text": "Parcele em 10x"}, {"text": "Envio Imediato"}]})

    def test_anuncio_mudado_por_fora_pede_para_conferir(self):
        self._conectar()
        self._com_anuncio()
        a = self.ga.propor("4445556666", "editar_anuncio", "x", detalhes={"recurso": self.rec, "descricoes": ["Nova um.", "Nova dois."]})
        self.ads[0]["adGroupAd"]["ad"]["responsiveSearchAd"]["headlines"][1]["text"] = "Mexeram Aqui"
        r = self.ga.aprovar(a["id"])
        self.assertEqual((r["status"], self._enviados()), ("erro", []))
        self.assertIn("Mexeram Aqui", r["detalhes"]["antes"]["titulos"])

    def _lote(self, provas=False):
        return [json.loads(d)["mutateOperations"] for _m, u, d, _c in self.chamadas
                if u.endswith("googleAds:mutate") and bool(json.loads(d).get("validateOnly")) == provas]

    def test_video_que_o_google_nao_edita_vira_anuncio_novo_e_pausa_o_antigo(self):
        self._conectar()
        self._com_anuncio("DEMAND_GEN_VIDEO_RESPONSIVE_AD")
        ad = self.ads[0]["adGroupAd"]["ad"]
        del ad["responsiveSearchAd"]
        ad["demandGenVideoResponsiveAd"] = {"headlines": [{"text": "Velho", "assetPerformanceLabel": "GOOD"}], "longHeadlines": [{"text": "Longo"}],
                                            "descriptions": [{"text": "Desc"}], "videos": [{"asset": "customers/4445556666/assets/1", "policySummaryInfo": {"x": 1}}],
                                            "logoImages": [{"asset": "customers/4445556666/assets/2"}], "businessName": {"text": "Loja"}}
        self.ads[0]["adGroup"]["resourceName"] = "customers/4445556666/adGroups/5"
        lista = self.ga.anuncios("4445556666")["anuncios"]
        self.assertEqual((lista[0]["da_para_trocar"], lista[0]["titulos_longos"]), (True, ["Longo"]))
        self.recusa = "/ads:mutate"
        a = self.ga.propor("4445556666", "editar_anuncio", "x", detalhes={"recurso": self.rec, "titulos": ["Título novo com mais de trinta letras"]})
        self.assertTrue(a["detalhes"]["recriar"])
        self.assertEqual((len(self._lote(True)), self._lote()), (1, []))                # até aqui, só validação
        r = self.ga.aprovar(a["id"])
        self.assertEqual(r["status"], "aplicada", r["resultado"])
        [[novo, velho]] = self._lote()
        self.assertEqual(novo["adGroupAdOperation"]["create"]["ad"]["demandGenVideoResponsiveAd"], {
            "headlines": [{"text": "Título novo com mais de trinta letras"}], "longHeadlines": [{"text": "Longo"}], "descriptions": [{"text": "Desc"}],
            "videos": [{"asset": "customers/4445556666/assets/1"}], "logoImages": [{"asset": "customers/4445556666/assets/2"}], "businessName": {"text": "Loja"}})
        self.assertEqual(velho["adGroupAdOperation"]["update"], {"resourceName": self.rec, "status": "PAUSED"})

    def test_performance_max_troca_so_os_textos_que_mudaram(self):
        self._conectar()
        self.ga.sincronizar_contas()
        g = "customers/4445556666/assetGroups/7"
        itens = [("HEADLINE", t) for t in ("Um", "Dois", "Três")] + [("LONG_HEADLINE", "Longo"), ("DESCRIPTION", "D1"), ("DESCRIPTION", "D2")]
        self.consulta = lambda q: [{"assetGroup": {"resourceName": g, "name": "G"}, "campaign": {"name": "PMax"}, "asset": {"textAsset": {"text": t}},
                                    "assetGroupAsset": {"resourceName": f"lig/{i}", "fieldType": f}} for i, (f, t) in enumerate(itens)] if "FROM asset_group_asset" in q else None
        a = self.ga.propor("4445556666", "editar_anuncio", "x", detalhes={"recurso": g, "titulos": ["Um", "Dois", "Quatro"]})
        self.assertEqual(self.ga.aprovar(a["id"])["status"], "aplicada")
        [ops] = self._lote()
        self.assertEqual(ops[0]["assetOperation"]["create"]["textAsset"], {"text": "Quatro"})
        self.assertEqual(ops[1]["assetGroupAssetOperation"]["create"]["fieldType"], "HEADLINE")
        self.assertEqual(ops[2:], [{"assetGroupAssetOperation": {"remove": "lig/2"}}])

    def _publicos(self, crits, agrupado=False):
        self._conectar()
        self.ga.sincronizar_contas()
        p = "customers/4445556666/"
        self.crits = crits

        def consulta(q):
            if "FROM ad_group_criterion" in q:
                return [{"adGroup": {"id": "5"}, "adGroupCriterion": x} for x in self.crits]
            if "FROM ad_group WHERE" in q:
                return [{"adGroup": {"id": "5", "name": "G1", "resourceName": p + "adGroups/5", "audienceSetting": {"useAudienceGrouped": agrupado}},
                         "campaign": {"name": "Vídeo", "status": "ENABLED"}}]
            if "FROM audience" in q:
                return [{"audience": {"resourceName": p + "audiences/3", "name": "Velho", "dimensions": [
                    {"audienceSegments": {"segments": [{"userInterest": {"userInterestCategory": p + "userInterests/80"}}]}}, {"gender": {"genders": ["MALE"]}}]}}]
            if "FROM user_interest" in q:
                return [{"userInterest": {"resourceName": p + f"userInterests/{n}", "name": nome, "taxonomyType": "IN_MARKET"}} for n, nome in ((80, "Moda"), (81, "Viagem"))]
            if "FROM user_list" in q:
                return [{"userList": {"resourceName": p + "userLists/9", "name": "Compradores", "sizeForDisplay": "1200"}}]
            return []
        self.consulta = consulta
        return p

    def test_publico_agrupado_cria_outro_e_nao_mexe_no_antigo(self):
        p = self._publicos([])
        self.crits = [{"resourceName": p + "adGroupCriteria/5~1", "type": "AUDIENCE", "audience": {"audience": p + "audiences/3"}}]
        lido = self.ga.publicos("4445556666", buscar="viagem")
        self.assertEqual(lido["grupos"][0]["publico"]["segmentos"][0]["nome"], "Moda")
        self.assertEqual(lido["disponiveis"]["listas_remarketing"][0]["nome"], "Compradores")
        self.assertEqual(len(lido["interesses_encontrados"]), 2)
        a = self.ga.propor("4445556666", "mudar_publico", "x", detalhes={"grupo_id": "5", "incluir": [p + "userInterests/81"], "tirar": [p + "userInterests/80"],
                                                                        "excluir": [p + "userLists/9"], "idades": ["25-34", "65+"]})
        self.assertEqual((a["detalhes"]["resumo"]["entra"], a["detalhes"]["resumo"]["sai"]), (["Viagem"], ["Moda"]))
        self.assertEqual(self._lote(), [])
        self.assertEqual(self.ga.aprovar(a["id"])["status"], "aplicada")
        [[cria, tira, liga]] = self._lote()
        dims = cria["audienceOperation"]["create"]["dimensions"]
        self.assertIn({"gender": {"genders": ["MALE"]}}, dims)                          # o que não foi pedido continua
        self.assertIn({"age": {"ageRanges": [{"minAge": 25, "maxAge": 34}, {"minAge": 65}], "includeUndetermined": False}}, dims)
        self.assertEqual(tira, {"adGroupCriterionOperation": {"remove": p + "adGroupCriteria/5~1"}})
        self.assertEqual(liga["adGroupCriterionOperation"]["create"]["audience"], {"audience": p + "audiences/-1"})

    def test_publico_solto_e_mudanca_por_fora(self):
        p = self._publicos([])
        self.crits = [{"resourceName": p + "adGroupCriteria/5~80", "type": "USER_INTEREST", "userInterest": {"userInterestCategory": p + "userInterests/80"}}]
        det = {"grupo_id": "5", "incluir": [p + "userInterests/81"], "generos": ["mulheres"]}
        a = self.ga.propor("4445556666", "mudar_publico", "x", detalhes=det)
        self.crits = [*self.crits, {"resourceName": p + "adGroupCriteria/5~99", "type": "USER_LIST", "userList": {"userList": p + "userLists/9"}}]
        self.assertEqual((self.ga.aprovar(a["id"])["status"], self._lote()), ("erro", []))
        self.assertEqual(self.ga.aprovar(a["id"])["status"], "aplicada")                 # conferiu e aprovou de novo
        [ops] = self._lote()
        self.assertEqual([o["adGroupCriterionOperation"]["create"] for o in ops], [
            {"adGroup": p + "adGroups/5", "userInterest": {"userInterestCategory": p + "userInterests/81"}},
            {"adGroup": p + "adGroups/5", "gender": {"type": "MALE"}, "negative": True}])
        for ruim in ({"grupo_id": "5"}, {"grupo_id": "5", "incluir": ["Moda"]}, {"grupo_id": "5", "idades": ["20-30"]}, {"grupo_id": "5", "incluir": ["customers/1/userInterests/8"]},
                     {"grupo_id": "5", "tirar": [p + "userInterests/12"]}):
            with self.assertRaises(ValueError, msg=str(ruim)):
                self.ga.propor("4445556666", "mudar_publico", "x", detalhes=ruim)

    def test_textos_que_o_google_recusaria(self):
        self._conectar()
        self._com_anuncio()
        for det in ({"titulos": ["a" * 31, "b", "c"]}, {"titulos": ["A", "a", "b"]}, {"descricoes": ["só uma"]}, {},
                    {"titulos": ["Loja Exemplo", "Compre Já", "Frete Rápido"]}):
            with self.assertRaises(ValueError, msg=str(det)):
                self.ga.propor("4445556666", "editar_anuncio", "x", detalhes={"recurso": self.rec, **det})
        with self.assertRaises(ValueError):
            self.ga.propor("4445556666", "editar_anuncio", "x", detalhes={"recurso": "customers/999/adGroupAds/5~9", "caminho1": "x"})
        self._com_anuncio("RESPONSIVE_DISPLAY_AD")
        with self.assertRaises(ValueError):
            self.ga.propor("4445556666", "editar_anuncio", "x", detalhes={"recurso": self.rec, "caminho1": "x"})

    def test_conexao_mcc_e_segredo_fora_do_banco(self):
        c = self._conectar()
        self.assertEqual((c["nome"], c["login_id"], c["id_formatado"]), ("Loja Exemplo", "1112223333", "444-555-6666"))
        self.assertEqual([x["id"] for x in self.ga.contas()], ["4445556666"])      # a MCC não entra
        self.assertNotIn(b"RT1", (Path(self.dir.name) / "h.db").read_bytes())
        self.assertNotIn("GOCSPX", json.dumps(self.ga.painel()))
        busca = [x for x in self.chamadas if "googleAds:search" in x[1]][-1]
        self.assertEqual(busca[3]["login-customer-id"], "1112223333")
        self.assertIn("/v24/", busca[1])                                           # v25 fora do ar: caiu para a v24

    def test_metricas(self):
        c = self._conectar()
        m = self.ga.coletar(c, HOJE)
        self.assertEqual(m["ult30"]["custo"], 3900)
        self.assertEqual(m["campanhas"][0]["cpa"], 40)
        self.assertEqual(m["campanhas"][0]["perda_orcamento"], 22.0)
        self.assertEqual(m["campanhas"][0]["var_cpa"], -20.0)                      # 50 → 40
        self.assertEqual([t["termo"] for t in m["termos_sem_conversao"]], ["vagas emprego loja"])
        self.assertEqual(m["desperdicio_termos"], 120)
        self.assertEqual(m["ontem"]["custo"], 130)
        self.assertFalse(m["rastreamento_suspeito"])

    def test_analise_valida_e_aplica_so_com_aprovacao(self):
        c = self._conectar()
        self.respostas.append(json.dumps({"resumo": "Search com CPA bom e limitado por orçamento.", "saude": 74,
                                          "alertas": ["Índice de qualidade 3 em 'loja exemplo'"], "acoes": [
            {"tipo": "orcamento", "titulo": "Subir verba Search", "detalhes": {"campanha_id": "11", "orcamento_diario": 125}},
            {"tipo": "orcamento", "titulo": "exagero", "detalhes": {"campanha_id": "11", "orcamento_diario": 400}},
            {"tipo": "orcamento", "titulo": "compartilhado", "detalhes": {"campanha_id": "12", "orcamento_diario": 60}},
            {"tipo": "negativar_termos", "titulo": "Negativar emprego",
             "detalhes": {"campanha_id": "11", "termos": ["Vagas  Emprego", "vagas emprego", "grátis"]}},
            {"tipo": "pausar_campanha", "titulo": "inventada", "detalhes": {"campanha_id": "999"}}]}))
        an = self.ga.analisar(c["id"], HOJE)
        self.assertEqual(an["saude"], 74)
        self.assertIn("CPA alvo: 45", self.prompt[0])
        self.assertEqual(self.prompt[1]["origem"], "googleads")
        props = {a["titulo"]: a for a in self.ga.acoes(c["id"])}
        self.assertEqual(set(props), {"Subir verba Search", "Negativar emprego"})
        self.assertFalse([x for x in self.chamadas if x[1].endswith(":mutate")])     # nada aplicado sozinho
        neg = props["Negativar emprego"]
        self.assertEqual(neg["detalhes"]["termos"], ["vagas emprego", "grátis"])
        r = self.ga.aprovar(props["Subir verba Search"]["id"])
        self.assertEqual(r["status"], "aplicada", r["resultado"])
        self.assertIn("R$ 100,00 → R$ 125,00", r["resultado"])
        mut = [x for x in self.chamadas if x[1].endswith("campaignBudgets:mutate")][-1]
        self.assertEqual(json.loads(mut[2])["operations"][0], {"update": {
            "resourceName": "customers/4445556666/campaignBudgets/91", "amountMicros": "125000000"}, "updateMask": "amount_micros"})
        self.ga.aprovar(neg["id"])
        mut = [x for x in self.chamadas if x[1].endswith("campaignCriteria:mutate")][-1]
        ops = json.loads(mut[2])["operations"]
        self.assertEqual(ops[0]["create"], {"campaign": "customers/4445556666/campaigns/11", "negative": True,
                                            "keyword": {"text": "vagas emprego", "matchType": "PHRASE"}})
        with self.assertRaises(ValueError):
            self.ga.aprovar(neg["id"])
        self.assertTrue(any("Google Ads" in x or "Loja Exemplo" in x for x in self.ga.resumo_linhas()))

    def test_pedido_manual_e_erro_da_api(self):
        c = self._conectar()
        self.respostas.append(json.dumps({"resumo": "ok", "acoes": []}))
        self.ga.analisar(c["id"], HOJE)
        a = self.ga.propor(c["id"], "pausar_palavra", "Pausar palavra cara", "",
                           {"recurso": "customers/4445556666/adGroupCriteria/5~7"})
        with patch.object(self.api, "mutate", side_effect=self.api.ErroGoogleAds("CLOUD_PROJECT_NOT_APPROVED_FOR_PRODUCTION")):
            r = self.ga.aprovar(a["id"])
        self.assertEqual(r["status"], "erro")
        with self.assertRaises(ValueError):
            self.ga.propor(c["id"], "pausar_palavra", "x", "", {"recurso": "customers/1/adGroupCriteria/9~9"})

    def test_uma_analise_por_vez_e_proposta_substituida_explicada(self):
        import threading
        c = self._conectar()
        segura, entrou = threading.Event(), threading.Event()
        with patch.object(self.ga, "analisar", side_effect=lambda *a, **k: (entrou.set(), segura.wait(5))):
            self.assertTrue(self.ga.analisar_em_segundo_plano(c["id"]))
            self.assertTrue(entrou.wait(5))
            self.assertFalse(self.ga.analisar_em_segundo_plano(c["id"]))          # clique duplo não roda outra
            segura.set()
            for _ in range(100):
                if self.ga._UMA_POR_VEZ.acquire(blocking=False):
                    self.ga._UMA_POR_VEZ.release()
                    break
                import time
                time.sleep(0.02)
        for _ in range(2):
            self.respostas.append(json.dumps({"resumo": "ok", "acoes": [{"tipo": "alerta", "titulo": "Conferir tag"}]}))
        self.ga.analisar(c["id"], HOJE)
        velha = self.ga.acoes(c["id"])[0]
        self.ga.analisar(c["id"], HOJE)
        with self.assertRaises(ValueError) as e:
            self.ga.aprovar(velha["id"])
        self.assertIn("análise mais nova", str(e.exception))

    def test_criar_campanha_de_pesquisa(self):
        c = self._conectar()
        grupo = {"nome": "Camisetas", "palavras": [{"texto": "camiseta masculina", "correspondencia": "PHRASE"}, "camiseta básica"],
                 "titulos": ["Camisetas Masculinas", "Frete Grátis Acima de R$199", "Compre na Loja Exemplo"],
                 "descricoes": ["Algodão premium, caimento perfeito. Troca grátis em 30 dias.", "Peça já a sua."],
                 "caminho1": "camisetas", "caminho2": "masculinas"}
        base = {"nome": "Pesquisa | Camisetas", "orcamento_diario": 50, "lance": "conversoes", "locais": ["São Paulo"],
                "url_final": "https://loja.exemplo.com/camisetas", "negativas": ["vagas", "grátis"], "grupos": [grupo]}
        ruim = {**base, "grupos": [{**grupo, "titulos": ["Um título que passa e muito dos trinta caracteres", "a"]}]}
        with self.assertRaises(ValueError) as e:
            self.ga.propor(c["id"], "criar_campanha_pesquisa", "x", "", ruim)
        self.assertIn("de 3 a 15 títulos", str(e.exception))
        self.assertIn("passam do limite", str(e.exception))
        a = self.ga.propor(c["id"], "criar_campanha_pesquisa", "Campanha camisetas", "", base)
        self.assertFalse([x for x in self.chamadas if "mutate" in x[1]])
        r = self.ga.aprovar(a["id"], ativar=False)
        self.assertEqual(r["status"], "aplicada", r["resultado"])
        self.assertIn("PAUSADA", r["resultado"])
        ops = json.loads([x for x in self.chamadas if x[1].endswith("googleAds:mutate")][-1][2])["mutateOperations"]
        camp = ops[1]["campaignOperation"]["create"]
        self.assertEqual((camp["status"], camp["advertisingChannelType"], camp["campaignBudget"]),
                         ("PAUSED", "SEARCH", "customers/4445556666/campaignBudgets/-1"))
        self.assertEqual(ops[0]["campaignBudgetOperation"]["create"]["amountMicros"], "50000000")
        crits = [o["campaignCriterionOperation"]["create"] for o in ops if "campaignCriterionOperation" in o]
        self.assertIn({"campaign": "customers/4445556666/campaigns/-2", "location": {"geoTargetConstant": "geoTargetConstants/1001773"}}, crits)
        self.assertEqual(sum(1 for x in crits if x.get("negative")), 2)
        ad = [o for o in ops if "adGroupAdOperation" in o][0]["adGroupAdOperation"]["create"]["ad"]
        self.assertEqual(ad["finalUrls"], ["https://loja.exemplo.com/camisetas"])
        self.assertEqual(len(ad["responsiveSearchAd"]["headlines"]), 3)
        kws = [o["adGroupCriterionOperation"]["create"]["keyword"] for o in ops if "adGroupCriterionOperation" in o]
        self.assertEqual(kws[1], {"text": "camiseta básica", "matchType": "PHRASE"})

    def _anexos(self):
        import io
        import subprocess
        from PIL import Image
        from haizen.central import anexos
        from haizen.producao.ferramentas import ffmpeg
        b = io.BytesIO(); Image.new("RGB", (1600, 1000), (200, 50, 50)).save(b, "JPEG")
        foto = anexos.salvar("criativo.jpg", b.getvalue())["id"]
        b = io.BytesIO(); Image.new("RGBA", (400, 160), (0, 0, 0, 255)).save(b, "PNG")
        logo = anexos.salvar("logo.png", b.getvalue())["id"]
        mov = Path(self.dir.name) / "YOUTUBE.mov"
        subprocess.run([ffmpeg(), "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=d=12:s=1280x720:r=25",
                        "-pix_fmt", "yuv420p", str(mov)], check=True)
        video = anexos.salvar("YOUTUBE.mov", mov.read_bytes())["id"]
        return foto, logo, video

    def test_demand_gen_com_video_do_anexo_e_imagem(self):
        from haizen.googleads import midia
        c = self._conectar()
        foto, logo, video = self._anexos()
        info = midia.info_video(video)
        self.assertEqual((info["segundos"], info["largura"], info["proporcao"]), (12.0, 1280, "16:9 (horizontal)"))
        with self.assertRaises(ValueError):
            midia.arquivo("/etc/passwd")
        det = {"nome": "YouTube | Camisetas", "orcamento_diario": 40, "url_final": "https://loja.exemplo.com",
               "nome_empresa": "Loja Exemplo", "logo": f"[anexo:{logo}]",
               "anuncio_video": {"videos": [f"anexo:{video}"], "titulos": ["Camisetas que duram"],
                                 "titulos_longos": ["Camisetas premium com frete grátis acima de R$ 199"],
                                 "descricoes": ["Algodão de verdade. Troca grátis."], "cta": "SHOP_NOW"},
               "anuncio_imagem": {"imagens": [foto], "titulos": ["Nova coleção"], "descricoes": ["Peça já a sua."]}}
        with self.assertRaises(ValueError) as e:
            self.ga.propor(c["id"], "criar_campanha_demand_gen", "x", "", {**det, "nome_empresa": "Um nome de empresa longo demais aqui"})
        self.assertIn("nome_empresa", str(e.exception))
        a = self.ga.propor(c["id"], "criar_campanha_demand_gen", "Campanha YouTube", "", det)
        with patch.object(midia, "subir_youtube", return_value="dQw4w9WgXcQ") as up:
            r = self.ga.aprovar(a["id"], ativar=False, em_segundo_plano=False)
        self.assertEqual(r["status"], "aplicada", r["resultado"])
        up.assert_called_once()
        ops = json.loads([x for x in self.chamadas if x[1].endswith("googleAds:mutate")][-1][2])["mutateOperations"]
        camp = [o for o in ops if "campaignOperation" in o][0]["campaignOperation"]["create"]
        self.assertEqual((camp["advertisingChannelType"], camp["status"]), ("DEMAND_GEN", "PAUSED"))
        assets = [o["assetOperation"]["create"] for o in ops if "assetOperation" in o]
        self.assertIn({"youtubeVideoId": "dQw4w9WgXcQ"}, [x.get("youtubeVideoAsset") for x in assets])
        self.assertEqual(sum(1 for x in assets if x.get("type") == "IMAGE"), 4)           # logo + 3 cortes
        ads = [o["adGroupAdOperation"]["create"]["ad"] for o in ops if "adGroupAdOperation" in o]
        dv = ads[0]["demandGenVideoResponsiveAd"]
        self.assertEqual(dv["businessName"], {"text": "Loja Exemplo"})
        self.assertTrue(ads[1]["demandGenMultiAssetAd"]["squareMarketingImages"])
        crit = [o["adGroupCriterionOperation"]["create"] for o in ops if "adGroupCriterionOperation" in o]
        self.assertIn({"adGroup": crit[0]["adGroup"], "language": {"languageConstant": "languageConstants/1014"}}, crit)

    def test_display_em_segundo_plano(self):
        import time as _t
        c = self._conectar()
        foto, logo, _ = self._anexos()
        a = self.ga.propor(c["id"], "criar_campanha_display", "Display", "", {
            "nome": "Display | Remarketing", "orcamento_diario": 20, "url_final": "https://loja.exemplo.com",
            "nome_empresa": "Loja Exemplo", "logo": logo, "imagens": [foto], "titulos": ["Volte e ganhe 10%"],
            "titulo_longo": "Sua camiseta favorita está esperando por você", "descricoes": ["Frete grátis acima de R$ 199."]})
        r = self.ga.aprovar(a["id"])
        self.assertEqual(r["status"], "aplicando")
        for _ in range(100):
            if self.ga.acao(a["id"])["status"] != "aplicando":
                break
            _t.sleep(0.05)
        self.assertEqual(self.ga.acao(a["id"])["status"], "aplicada", self.ga.acao(a["id"])["resultado"])
        ops = json.loads([x for x in self.chamadas if x[1].endswith("googleAds:mutate")][-1][2])["mutateOperations"]
        ad = [o for o in ops if "adGroupAdOperation" in o][0]["adGroupAdOperation"]["create"]["ad"]["responsiveDisplayAd"]
        self.assertEqual(ad["longHeadline"], {"text": "Sua camiseta favorita está esperando por você"})
        self.assertTrue(ad["marketingImages"] and ad["squareMarketingImages"] and ad["squareLogoImages"])

    def test_video_processando_espera_e_orcamento_minimo(self):
        from haizen.googleads import midia
        c = self._conectar()
        foto, logo, video = self._anexos()
        a = self.ga.propor(c["id"], "criar_campanha_demand_gen", "YT", "", {
            "nome": "YT Teste", "orcamento_diario": 15, "url_final": "https://loja.exemplo.com", "nome_empresa": "Loja",
            "logo": logo, "anuncio_video": {"videos": [video], "titulos": ["a"], "titulos_longos": ["b"], "descricoes": ["c"]}})
        processando = self.api.ErroGoogleAds("YOUTUBE_VIDEO_DURATION_NOT_DEFINED: unknown duration")
        orig = self.api.mutate_tudo
        chamadas = []

        def mut(conta, ops):
            chamadas.append(1)
            if len(chamadas) == 1:
                raise processando
            return orig(conta, ops)
        with patch.object(midia, "subir_youtube", return_value="abcdefghijk") as up, \
                patch.object(self.api, "mutate_tudo", side_effect=mut), patch("haizen.googleads.time.sleep"):
            r = self.ga.aprovar(a["id"], em_segundo_plano=False)
        self.assertEqual(r["status"], "aplicada", r["resultado"])
        self.assertEqual(len(chamadas), 2)
        up.assert_called_once()
        b = self.ga.propor(c["id"], "criar_campanha_demand_gen", "YT2", "", {**{k: v for k, v in self.ga.acao(a["id"])["detalhes"].items() if not k.startswith("_")}, "nome": "YT Teste 2"})
        with patch.object(midia, "subir_youtube") as up2, patch.object(self.api, "mutate_tudo", side_effect=self.api.ErroGoogleAds(
                self.api._mensagem(400, {"error": {"details": [{"errors": [{"errorCode": {"campaignBudgetError": "BUDGET_BELOW_PER_DAY_MINIMUM"},
                  "message": "x", "details": {"budgetPerDayMinimumErrorDetails": {"currencyCode": "BRL",
                  "minimumBudgetAmountMicros": "25000000"}}}]}]}}))):
            r = self.ga.aprovar(b["id"], em_segundo_plano=False)
        up2.assert_not_called()                                   # vídeo já estava no YouTube: não sobe de novo
        self.assertEqual(r["status"], "erro")
        self.assertIn("mínimo R$ 25,00 por dia", r["resultado"])
        self.assertIn(r["id"], [x["id"] for x in self.ga.acoes(c["id"], ("proposta", "erro"))])
        e = self.ga.editar(r["id"], {**r["detalhes"], "orcamento_diario": 30})
        x = self.ga.propor(c["id"], "alerta", "x")
        self.ga._mudar_acao(x["id"], status="erro")
        self.assertEqual(self.ga.rejeitar(x["id"])["status"], "rejeitada")          # com erro também some
        self.assertEqual((e["status"], e["detalhes"]["orcamento_diario"]), ("proposta", 30.0))
        self.assertEqual(e["detalhes"]["anuncio_video"]["videos"], [{"youtube": "abcdefghijk"}])

    def test_mensagens_de_erro_claras(self):
        corpo = {"error": {"message": "x", "details": [{"errors": [{"errorCode": {"authorizationError":
                 "CLOUD_PROJECT_NOT_APPROVED_FOR_PRODUCTION"}, "message": "no"}]}]}}
        self.assertIn("Explorer", self.api._mensagem(403, corpo))
        self.assertIn("conecte de novo", self.api._mensagem(400, {"error": "invalid_grant"}))


if __name__ == "__main__":
    unittest.main()


class CortesTests(unittest.TestCase):
    def test_pecas_ja_no_formato_nao_sao_recortadas_e_respeitam_o_limite(self):
        import tempfile
        from pathlib import Path
        from PIL import Image
        from haizen.googleads import midia
        d = Path(tempfile.mkdtemp()); refs = []
        for n in range(10):
            for w, h in ((1200, 1200), (1200, 628), (960, 1200)):
                f = d / f"p{n}_{w}x{h}.png"; Image.new("RGB", (w, h), (n * 20, w % 255, h % 255)).save(f); refs.append(str(f))
        with patch.object(midia, "arquivo", side_effect=lambda r: Path(r)):
            dg = midia.selecionar_cortes(refs, ("paisagem", "quadrada", "retrato"), 20, ("paisagem", "quadrada"))
            disp = midia.selecionar_cortes(refs, ("paisagem", "quadrada"), 15, ("paisagem", "quadrada"))
        self.assertEqual(sum(len(v) for v in dg.values()), 20)
        self.assertTrue(all(dg[f] for f in dg))
        self.assertEqual(sum(len(v) for v in disp.values()), 15)

    def test_botao_curto(self):
        from haizen import googleads
        self.assertEqual(googleads._cta_curto("Comprar agora"), "Comprar")
        self.assertEqual(googleads._cta_curto(""), "Saiba mais")

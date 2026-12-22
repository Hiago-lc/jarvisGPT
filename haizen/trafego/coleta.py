"""Os números do Meta Ads lidos pelo Atlas (sem Claude) e entregues prontos ao gestor.

Antes o gestor buscava conta por conta, ferramenta por ferramenta: era a parte cara da análise.
Aqui uma dúzia de leituras traz campanhas, conjuntos, anúncios e os quatro períodos já resumidos,
e o Claude só interpreta. Se a leitura falhar, a análise volta a ser feita do jeito antigo.
"""
from __future__ import annotations

import calendar
import datetime as dt
import json

from haizen import indicadores
from haizen.trafego import envio

LIMITE = 60_000                                # caracteres do bloco de dados no pedido
_NIVEIS = {"campaign": ("campaigns", "campanhas"), "adset": ("adsets", "conjuntos"), "ad": ("ads", "anuncios")}
_CAMPOS = {
    "campaign": "id,name,status,effective_status,objective,daily_budget,lifetime_budget,bid_strategy,updated_time",
    "adset": "id,name,status,effective_status,campaign_id,daily_budget,lifetime_budget,optimization_goal,destination_type,"
             "targeting,learning_stage_info,updated_time",
    "ad": "id,name,status,effective_status,campaign_id,adset_id,creative{id,name,title,body,call_to_action_type,object_type,video_id},"
          "updated_time",
}


def periodos(hoje: dt.date) -> dict[str, tuple[dt.date, dt.date]]:
    o = hoje - dt.timedelta(days=1)
    d = dt.timedelta
    return {"ontem": (o, o), "7d": (o - d(days=6), o), "7d_anteriores": (o - d(days=13), o - d(days=7)), "30d": (o - d(days=29), o)}


def _numeros(l: dict, principal: str) -> dict:
    b = indicadores.meta_linha(l)
    r = indicadores.meta_resumo(b, principal)
    out = {k: r[k] for k in ("gasto", "impressoes", "alcance", "frequencia", "cliques_link", "ctr", "cpc", "cpm", "resultados", "custo_resultado",
                             "roas") if r.get(k)}
    out["gasto"] = r["gasto"]
    outros = {k: round(b[k], 2) for k in ("compras", "leads", "conversas", "cadastros", "carrinho", "checkout", "visitas") if b[k] and k != principal}
    if outros:
        out["outros"] = outros
    if b["videos"] and b["impressoes"]:
        out["taxa_gancho_pct"] = round(b["videos"] / b["impressoes"] * 100, 1)
        tp = indicadores._acao(l.get("video_thruplay_watched_actions"), ("video_view",))
        if tp:
            out["thruplay"] = int(tp)
    return out


def _item(x: dict, nivel: str) -> dict:
    out = {"id": x["id"], "nome": x.get("name"), "status": x.get("effective_status") or x.get("status")}
    for k, nome in (("objective", "objetivo"), ("campaign_id", "campanha_id"), ("adset_id", "conjunto_id"), ("bid_strategy", "lance"),
                    ("optimization_goal", "otimiza_para"), ("destination_type", "destino")):
        if x.get(k):
            out[nome] = x[k]
    for k, nome in (("daily_budget", "orcamento_diario"), ("lifetime_budget", "orcamento_vitalicio")):
        if int(x.get(k) or 0):
            out[nome] = int(x[k]) / 100
    if (x.get("learning_stage_info") or {}).get("status"):
        out["aprendizado"] = x["learning_stage_info"]["status"]
    if x.get("targeting"):
        t = json.dumps(x["targeting"], ensure_ascii=False)
        out["publico"] = x["targeting"] if len(t) <= 1200 else t[:1200] + "… (cortado)"
    c = x.get("creative") or {}
    if c:
        out["criativo"] = {k: v for k, v in {"id": c.get("id"), "titulo": (c.get("title") or "")[:120], "texto": (c.get("body") or "")[:350],
                                             "cta": c.get("call_to_action_type"), "formato": "video" if c.get("video_id") else (c.get("object_type") or "").lower()}.items() if v}
    if nivel != "campaign":
        out["alterado_em"] = (x.get("updated_time") or "")[:10]
    return out


def conta(c: dict, hoje: dt.date) -> dict:
    """Tudo o que a análise diária precisa. Levanta erro se o Meta não responder."""
    act, ps = envio._act(c["id"]), periodos(hoje)
    por_faixa = {(i.isoformat(), f.isoformat()): nome for nome, (i, f) in ps.items()}
    faixas = json.dumps([{"since": i, "until": f} for i, f in por_faixa])
    campos = indicadores._CAMPOS_META + ",video_thruplay_watched_actions"
    contas = indicadores._meta_get(f"{act}/insights", fields=campos, time_ranges=faixas, limit=100)

    def faixa(l):
        return por_faixa.get((l.get("date_start"), l.get("date_stop")))
    base = {faixa(l): l for l in contas}
    fixo = c.get("resultado")
    principal = fixo if fixo in indicadores.RESULTADOS_META else indicadores.escolher_resultado(
        indicadores.meta_linha(base.get("30d") or {}), c.get("objetivo") or "")
    out = {"moeda": c.get("moeda") or "BRL", "resultado_principal": indicadores.RESULTADOS_META[principal],
           "periodos": {k: f"{i.isoformat()} a {f.isoformat()}" for k, (i, f) in ps.items()},
           "conta": {p: _numeros(base[p], principal) for p in ps if base.get(p)}}
    recente = (hoje - dt.timedelta(days=7)).isoformat()
    for nivel, (aresta, nome) in _NIVEIS.items():
        nums: dict[str, dict] = {}
        for l in indicadores._meta_get(f"{act}/insights", fields=f"{nivel}_id," + campos, level=nivel, time_ranges=faixas, limit=200):
            if faixa(l):
                nums.setdefault(str(l.get(f"{nivel}_id")), {})[faixa(l)] = _numeros(l, principal)
        itens = []
        for x in indicadores._meta_get(f"{act}/{aresta}", fields=_CAMPOS[nivel], limit=100):
            n = nums.get(str(x["id"])) or {}
            ativo = x.get("effective_status") == "ACTIVE"
            if ativo or n.get("7d") or n.get("7d_anteriores") or (x.get("updated_time") or "")[:10] >= recente:
                itens.append({**_item(x, nivel), "numeros": n})
        itens.sort(key=lambda y: (-(y["numeros"].get("7d") or {}).get("gasto", 0), y["status"] != "ACTIVE"))
        out[nome] = itens
    return _caber(out)


def _caber(d: dict) -> dict:
    """Corta os que menos gastam até caber, e diz quantos ficaram de fora."""
    cortes = {}
    while len(json.dumps(d, ensure_ascii=False)) > LIMITE:
        nome = max(("anuncios", "conjuntos", "campanhas"), key=lambda k: len(json.dumps(d[k], ensure_ascii=False)))
        if len(d[nome]) <= 5:
            break
        tira = max(1, len(d[nome]) // 6)
        d[nome] = d[nome][:-tira]
        cortes[nome] = cortes.get(nome, 0) + tira
    if cortes:
        d["fora_da_lista"] = {k: f"{v} que menos gastaram" for k, v in cortes.items()}
    return d


def mes(c: dict, m: str) -> dict:
    """Os números do relatório mensal (e do mês anterior), no formato do PDF."""
    ano, mm = map(int, m.split("-"))
    ini, fim = dt.date(ano, mm, 1), dt.date(ano, mm, calendar.monthrange(ano, mm)[1])
    fa = ini - dt.timedelta(days=1)
    d = indicadores._meta(c["id"], ini, fim, fa.replace(day=1), fa, c.get("objetivo") or "", c.get("resultado") or "")
    t, a, principal = d["total"], d["total_anterior"], d["resultado"]
    if not t["gasto"] and not t["impressoes"]:
        raise ValueError("a conta não teve anúncios no mês")
    linhas = indicadores._meta_get(f"{envio._act(c['id'])}/insights", fields="ad_id,ad_name," + indicadores._CAMPOS_META, level="ad",
                                   time_range=indicadores._faixa(ini, fim), limit=200)
    ads = [{"anuncio": l.get("ad_name"), **indicadores.meta_resumo(indicadores.meta_linha(l), principal)} for l in linhas]
    ads = sorted((x for x in ads if x["resultados"]), key=lambda x: (-x["resultados"], x["custo_resultado"] or 0))[:3]
    return {"nome_resultado": d["resultado_nome"].lower(),
            "kpis": {"investimento": t["gasto"], "resultados": t["resultados"], "custo_por_resultado": t["custo_resultado"],
                     "impressoes": t["impressoes"], "alcance": t["alcance"] or None, "cliques": t["cliques_link"], "ctr": t["ctr"], "cpm": t["cpm"],
                     "faturamento": t["valor"] or None, "roas": t["roas"]},
            "anterior": {"investimento": a["gasto"], "resultados": a["resultados"], "custo_por_resultado": a["custo_resultado"], "ctr": a["ctr"]}
            if a["gasto"] else {},
            "campanhas": [{"nome": x["nome"], "investimento": x["gasto"], "resultados": x["resultados"], "custo_por_resultado": x["custo_resultado"]}
                          for x in d["campanhas"] if x["gasto"]][:12],
            "melhores": [{k: x[k] for k in ("anuncio", "gasto", "resultados", "custo_resultado", "ctr")} for x in ads]}

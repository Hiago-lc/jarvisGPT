"""Públicos das campanhas: ler o que está ativo, o que existe na conta para usar, e trocar (com aprovação).

O Google tem dois jeitos. No agrupado (Demand Gen novo), o grupo aponta para UM público pronto, com interesses, listas,
idade e gênero dentro: para mudar, criamos um público novo e trocamos o ponteiro, sem mexer no antigo, que pode estar em
outras campanhas. No solto (Display, Pesquisa), cada interesse, lista ou idade é um critério do grupo.
"""
from __future__ import annotations

import re
import time

from haizen.googleads import api

IDADES = {"18-24": (18, 24), "25-34": (25, 34), "35-44": (35, 44), "45-54": (45, 54), "55-64": (55, 64), "65+": (65, None)}
GENEROS = {"mulheres": "FEMALE", "homens": "MALE"}
_TIPO = {"userLists": ("userList", "userList"), "userInterests": ("userInterest", "userInterestCategory"), "customAudiences": ("customAudience", "customAudience")}
_CRIT = ("ad_group_criterion.resource_name, ad_group_criterion.type, ad_group_criterion.negative, ad_group_criterion.display_name, ad_group_criterion.age_range.type, "
         "ad_group_criterion.gender.type, ad_group_criterion.parental_status.type, ad_group_criterion.income_range.type, ad_group_criterion.user_list.user_list, "
         "ad_group_criterion.user_interest.user_interest_category, ad_group_criterion.custom_audience.custom_audience, ad_group_criterion.audience.audience")
_TIPOS_CRIT = "('AUDIENCE', 'USER_LIST', 'USER_INTEREST', 'CUSTOM_AUDIENCE', 'AGE_RANGE', 'GENDER', 'PARENTAL_STATUS', 'INCOME_RANGE')"
_RECURSO = r"customers/(\d+)/(userLists|userInterests|customAudiences|audiences)/\d+"


def _tentar(c: dict, consulta: str, avisos: list, oque: str) -> list[dict]:
    try:
        return api.gaql(c, consulta)
    except api.ErroGoogleAds as e:
        avisos.append(f"não li {oque}: {str(e)[:200]}")
        return []


def _alvo(cr: dict) -> str:
    """O recurso (lista, interesse, público) que um critério usa."""
    for a, b in (*_TIPO.values(), ("audience", "audience")):
        if (cr.get(a) or {}).get(b):
            return cr[a][b]
    return ""


def _idade(tipo: str) -> str:
    m = re.fullmatch(r"AGE_RANGE_(\d+)_(\d+|UP)", tipo or "")
    return "" if not m else "65+" if m[2] == "UP" else f"{m[1]}-{m[2]}"


def _segmento(s: dict) -> str:
    return next((v for x in s.values() if isinstance(x, dict) for v in x.values() if isinstance(v, str) and v.startswith("customers/")), "")


def _nomes(c: dict, recursos: set[str]) -> dict[str, str]:
    out: dict = {}
    for tabela, chave, campo in (("user_list", "userList", "userLists"), ("user_interest", "userInterest", "userInterests"),
                                 ("custom_audience", "customAudience", "customAudiences"), ("audience", "audience", "audiences")):
        meus = sorted(r for r in recursos if f"/{campo}/" in r)[:200]
        if not meus:
            continue
        em = ", ".join(f"'{r}'" for r in meus)
        for l in _tentar(c, f"SELECT {tabela}.resource_name, {tabela}.name FROM {tabela} WHERE {tabela}.resource_name IN ({em})", [], ""):
            x = l.get(chave) or {}
            out[x.get("resourceName")] = x.get("name")
    return out


def _descrever_publico(a: dict, nomes: dict) -> dict:
    out: dict = {"nome": a.get("name"), "recurso": a.get("resourceName"), "segmentos": [], "excluidos": []}
    for d in a.get("dimensions") or []:
        for s in (d.get("audienceSegments") or {}).get("segments") or []:
            r = _segmento(s)
            out["segmentos"].append({"recurso": r, "nome": nomes.get(r) or r})
        if d.get("age"):
            out["idades"] = [f"{x.get('minAge')}-{x['maxAge']}" if x.get("maxAge") else f"{x.get('minAge')}+" for x in d["age"].get("ageRanges") or []]
        if d.get("gender"):
            out["generos"] = [k for k, v in GENEROS.items() if v in (d["gender"].get("genders") or [])]
    for s in (a.get("exclusionDimension") or {}).get("exclusions") or []:
        r = _segmento(s)
        out["excluidos"].append({"recurso": r, "nome": nomes.get(r) or r})
    return out


def ler(c: dict, campanha: str = "", buscar: str = "") -> dict:
    avisos: list = []
    grupos = api.gaql(c, """SELECT ad_group.id, ad_group.name, ad_group.status, ad_group.audience_setting.use_audience_grouped, campaign.name, campaign.status,
        campaign.advertising_channel_type FROM ad_group WHERE ad_group.status != 'REMOVED' AND campaign.status != 'REMOVED'""")
    crits = _tentar(c, f"SELECT ad_group.id, {_CRIT} FROM ad_group_criterion WHERE ad_group_criterion.status != 'REMOVED' AND ad_group_criterion.type IN {_TIPOS_CRIT}",
                    avisos, "os públicos dos grupos")
    auds = {(l.get("audience") or {}).get("resourceName"): l["audience"] for l in _tentar(
        c, "SELECT audience.resource_name, audience.name, audience.dimensions, audience.exclusion_dimension FROM audience WHERE audience.status = 'ENABLED'", avisos, "os públicos salvos")}
    listas = _tentar(c, "SELECT user_list.resource_name, user_list.name, user_list.type, user_list.size_for_display, user_list.size_for_search FROM user_list "
                        "WHERE user_list.membership_status = 'OPEN'", avisos, "as listas de remarketing")
    pers = _tentar(c, "SELECT custom_audience.resource_name, custom_audience.name FROM custom_audience WHERE custom_audience.status = 'ENABLED'", avisos, "os personalizados")
    sinais = _tentar(c, "SELECT asset_group.name, campaign.name, asset_group_signal.audience.audience, asset_group_signal.search_theme.text FROM asset_group_signal "
                        "WHERE campaign.status != 'REMOVED'", avisos, "os sinais do Performance Max")
    segs = {_segmento(s) for a in auds.values() for d in a.get("dimensions") or [] for s in (d.get("audienceSegments") or {}).get("segments") or []}
    segs |= {_segmento(s) for a in auds.values() for s in (a.get("exclusionDimension") or {}).get("exclusions") or []}
    nomes = _nomes(c, {*segs, *(_alvo(l.get("adGroupCriterion") or {}) for l in crits)} - {""})
    publicos = {r: _descrever_publico(a, nomes) for r, a in auds.items()}
    out = []
    for l in grupos:
        g, cp = l.get("adGroup") or {}, l.get("campaign") or {}
        if campanha and campanha.lower() not in str(cp.get("name") or "").lower():
            continue
        meus = [x.get("adGroupCriterion") or {} for x in crits if str((x.get("adGroup") or {}).get("id")) == str(g.get("id"))]
        item: dict = {"grupo_id": str(g.get("id")), "grupo": g.get("name"), "grupo_status": g.get("status"), "campanha": cp.get("name"), "campanha_status": cp.get("status"),
                      "tipo": cp.get("advertisingChannelType"), "publico": None, "inclui": [], "exclui": [], "idades_excluidas": [], "generos_excluidos": []}
        for x in meus:
            alvo = _alvo(x)
            if x.get("type") == "AUDIENCE":
                item["publico"] = publicos.get(alvo) or {"recurso": alvo, "nome": nomes.get(alvo)}
            elif alvo:
                item["exclui" if x.get("negative") else "inclui"].append({"recurso": alvo, "nome": x.get("displayName") or nomes.get(alvo) or alvo})
            elif x.get("negative") and x.get("ageRange"):
                item["idades_excluidas"].append(_idade(x["ageRange"].get("type")) or "idade desconhecida")
            elif x.get("negative") and x.get("gender"):
                item["generos_excluidos"].append({"MALE": "homens", "FEMALE": "mulheres"}.get(x["gender"].get("type"), "gênero desconhecido"))
        if not (item["publico"] or item["inclui"]):
            item["obs"] = "sem público definido: o Google escolhe sozinho para quem mostrar"
        out.append(item)
    r = {"grupos": out[:60], "performance_max": [{"campanha": (l.get("campaign") or {}).get("name"), "grupo": (l.get("assetGroup") or {}).get("name"),
                                                  "sinal": (publicos.get(((s.get("audience") or {}).get("audience")) or "") or {}).get("nome") or (s.get("searchTheme") or {}).get("text")}
                                                 for l in sinais for s in [l.get("assetGroupSignal") or {}]][:60],
         "disponiveis": {"publicos_salvos": list(publicos.values())[:40],
                         "listas_remarketing": [{"recurso": x.get("resourceName"), "nome": x.get("name"), "pessoas_display": x.get("sizeForDisplay"), "pessoas_pesquisa": x.get("sizeForSearch")}
                                                for x in ((l.get("userList") or {}) for l in listas)][:60],
                         "personalizados": [{"recurso": x.get("resourceName"), "nome": x.get("name")} for x in ((l.get("customAudience") or {}) for l in pers)][:40]},
         "avisos": avisos}
    if buscar:
        termo = re.sub(r"['\"\\%_\[\]]", " ", buscar).strip()[:60]
        r["interesses_encontrados"] = [{"recurso": x.get("resourceName"), "nome": x.get("name"), "tipo": {"IN_MARKET": "no mercado (querendo comprar)", "AFFINITY": "afinidade"}.get(x.get("taxonomyType"))}
                                       for x in ((l.get("userInterest") or {}) for l in _tentar(
                                           c, f"SELECT user_interest.resource_name, user_interest.name, user_interest.taxonomy_type FROM user_interest WHERE user_interest.name LIKE '%{termo}%' "
                                              "AND user_interest.taxonomy_type IN ('AFFINITY', 'IN_MARKET') LIMIT 40", avisos, "os interesses"))]
    return r


def validar(det: dict) -> dict:
    d: dict = {k: det[k] for k in ("resumo", "antes", "campanha_nome", "grupo") if k in det}
    d["grupo_id"] = str(det.get("grupo_id") or "")
    if not d["grupo_id"].isdigit():
        raise ValueError("falta o grupo_id (pegue em googleads_publicos)")
    for k in ("incluir", "tirar", "excluir"):
        d[k] = list(dict.fromkeys(str(x) for x in det.get(k) or []))[:30]
        ruim = [x for x in d[k] if not re.fullmatch(_RECURSO, x)]
        if ruim:
            raise ValueError(f"{k}: use os recursos de googleads_publicos, não o nome ({ruim[0][:60]})")
    if any("/userLists/" not in x for x in d["excluir"]):
        raise ValueError("só dá para excluir listas de remarketing")
    for k, opcoes in (("idades", IDADES), ("generos", GENEROS)):
        if det.get(k) is not None:
            d[k] = [x for x in opcoes if x in det[k]]
            if not d[k] or len(d[k]) != len(set(det[k])):
                raise ValueError(f"{k}: use {', '.join(opcoes)}")
    if not (d["incluir"] or d["tirar"] or d["excluir"] or "idades" in d or "generos" in d):
        raise ValueError("diga o que mudar no público")
    return d


def _montar(c: dict, det: dict) -> tuple[list[dict], dict, dict]:
    """(operações, o que mostrar, como está agora) a partir do estado atual da conta."""
    cid, gid = str(c["id"]), det["grupo_id"]
    if any(re.fullmatch(_RECURSO, r)[1] != cid for k in ("incluir", "tirar", "excluir") for r in det[k]):
        raise ValueError("público de outra conta")
    g = api.gaql(c, f"SELECT ad_group.resource_name, ad_group.name, ad_group.audience_setting.use_audience_grouped, campaign.name FROM ad_group WHERE ad_group.id = {gid}")
    if not g:
        raise ValueError("grupo de anúncios não encontrado nesta conta")
    ag = g[0].get("adGroup") or {}
    crits = [l.get("adGroupCriterion") or {} for l in api.gaql(
        c, f"SELECT {_CRIT} FROM ad_group_criterion WHERE ad_group.id = {gid} AND ad_group_criterion.status != 'REMOVED' AND ad_group_criterion.type IN {_TIPOS_CRIT}")]
    prontos = [x for x in crits if x.get("type") == "AUDIENCE"]
    agrupado = bool(prontos) or bool((ag.get("audienceSetting") or {}).get("useAudienceGrouped"))
    nomes = _nomes(c, {*det["incluir"], *det["tirar"], *det["excluir"], *(_alvo(x) for x in crits)} - {""})
    nome = lambda r: nomes.get(r) or r  # noqa: E731
    base = {"campanha_nome": (g[0].get("campaign") or {}).get("name") or "", "grupo": ag.get("name") or ""}
    resumo: dict = {"entra": [], "sai": [], "exclui": [nome(r) for r in det["excluir"]]}
    if "idades" in det:
        resumo["idades"] = det["idades"]
    if "generos" in det:
        resumo["generos"] = det["generos"]
    rec = ag.get("resourceName") or f"customers/{cid}/adGroups/{gid}"
    cria = lambda corpo: {"adGroupCriterionOperation": {"create": {"adGroup": rec, **corpo}}}  # noqa: E731
    tira = lambda x: {"adGroupCriterionOperation": {"remove": x["resourceName"]}}  # noqa: E731
    antes = {"criterios": sorted(x["resourceName"] for x in crits)}
    salvos = [r for r in det["incluir"] if "/audiences/" in r]
    ops: list = []
    if agrupado:
        if len(prontos) > 1:
            raise ValueError("este grupo usa mais de um público ao mesmo tempo: mude no Google Ads")
        atual: dict = {}
        if prontos:
            l = api.gaql(c, "SELECT audience.resource_name, audience.name, audience.dimensions, audience.exclusion_dimension FROM audience "
                            f"WHERE audience.resource_name = '{_alvo(prontos[0])}'")
            atual = (l[0].get("audience") if l else {}) or {}
            if not atual:
                raise ValueError("não consegui ler o público atual deste grupo")
        ops += [tira(x) for x in prontos]
        if salvos:
            if len(salvos) > 1 or len(det["incluir"]) > 1 or det["tirar"] or det["excluir"] or "idades" in det or "generos" in det:
                raise ValueError("um público salvo entra sozinho: ele já traz os interesses, as listas e as idades dele")
            resumo["entra"] = [nome(salvos[0])]
            resumo["sai"] = [atual["name"]] if atual else []
            return [*ops, cria({"audience": {"audience": salvos[0]}})], {**base, "resumo": resumo}, antes
        dims = {next(iter(d)): d[next(iter(d))] for d in atual.get("dimensions") or [] if d}
        segs = list((dims.get("audienceSegments") or {}).get("segments") or [])
        tem = {_segmento(s) for s in segs}
        faltam = [r for r in det["tirar"] if r not in tem]
        if faltam:
            raise ValueError(f"não está no público atual: {', '.join(map(nome, faltam))}")
        segs = [s for s in segs if _segmento(s) not in det["tirar"]]
        for r in det["incluir"]:
            if r not in tem:
                a, b = _TIPO[r.split("/")[2]]
                segs.append({a: {b: r}})
                resumo["entra"].append(nome(r))
        resumo["sai"] = [nome(r) for r in det["tirar"]]
        dims.pop("audienceSegments", None)
        if segs:
            dims["audienceSegments"] = {"segments": segs}
        if "idades" in det:
            dims["age"] = {"ageRanges": [{"minAge": a, **({"maxAge": b} if b else {})} for a, b in (IDADES[i] for i in det["idades"])],
                           "includeUndetermined": len(det["idades"]) == len(IDADES)}
        if "generos" in det:
            dims["gender"] = {"genders": [GENEROS[x] for x in det["generos"]], "includeUndetermined": len(det["generos"]) == 2}
        if not dims:
            raise ValueError("o público ficaria vazio: diga também o que entra no lugar")
        exc = list((atual.get("exclusionDimension") or {}).get("exclusions") or [])
        exc += [{"userList": {"userList": r}} for r in det["excluir"] if r not in {_segmento(s) for s in exc}]
        rn = f"customers/{cid}/audiences/-1"
        novo = {"resourceName": rn, "name": f"{base['grupo'][:80]} · {time.strftime('%d/%m/%Y %H:%M:%S')}", "dimensions": [{k: v} for k, v in dims.items()]}
        if exc:
            novo["exclusionDimension"] = {"exclusions": exc}
        antes["publico"] = atual.get("name") or ""
        return [{"audienceOperation": {"create": novo}}, *ops, cria({"audience": {"audience": rn}})], {**base, "resumo": resumo}, antes
    if salvos:
        raise ValueError("este grupo usa interesses e listas soltos: público salvo só entra em grupo de Demand Gen com público agrupado")
    por = {_alvo(x): x for x in crits if _alvo(x)}
    for r in det["tirar"]:
        if r not in por:
            raise ValueError(f"não está neste grupo: {nome(r)}")
        ops.append(tira(por[r]))
        resumo["sai"].append(nome(r))
    for r, neg in [*((r, False) for r in det["incluir"]), *((r, True) for r in det["excluir"])]:
        x = por.get(r)
        if x and bool(x.get("negative")) == neg:
            continue
        if x:
            ops.append(tira(x))
        a, b = _TIPO[r.split("/")[2]]
        ops.append(cria({a: {b: r}, **({"negative": True} if neg else {})}))
        if not neg:
            resumo["entra"].append(nome(r))
    for chave, campo, valores in (("idades", "ageRange", {k: f"AGE_RANGE_{a}_{b or 'UP'}" for k, (a, b) in IDADES.items()}), ("generos", "gender", GENEROS)):
        if chave not in det:
            continue
        ja = {(x.get(campo) or {}).get("type"): x for x in crits if x.get(campo)}
        for k, v in valores.items():
            x, quer = ja.get(v), k in det[chave]
            if quer and x and x.get("negative"):
                ops.append(tira(x))
            elif not quer and not (x and x.get("negative")):
                ops += [tira(x)] if x else []
                ops.append(cria({campo: {"type": v}, "negative": True}))
    if not ops:
        raise ValueError("o público já está assim")
    return ops, {**base, "resumo": resumo}, antes


def completar(c: dict, det: dict) -> dict:
    ops, mostrar, antes = _montar(c, det)
    try:
        api.mutate_tudo(c, ops, provar=True)
    except api.ErroGoogleAds as e:
        raise ValueError(f"o Google não aceita esta mudança de público: {e}") from None
    return {**det, **mostrar, "antes": antes}


def aplicar(c: dict, det: dict) -> dict:
    ops, mostrar, antes = _montar(c, det)
    if det.get("antes") != antes:
        det.update(mostrar, antes=antes)
        raise ValueError("o público foi mudado no Google Ads depois desta proposta. Atualizei: confira e aprove de novo se ainda quiser")
    return api.mutate_tudo(c, ops)

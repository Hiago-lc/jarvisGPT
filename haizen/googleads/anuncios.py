"""Ler e trocar os textos dos anúncios que já existem: Pesquisa, YouTube/Demand Gen, Display e Performance Max.

Nem todo tipo aceita troca direta, e isso muda de versão para versão da API. Por isso, antes de virar proposta, a
troca passa pelo modo de validação do Google (não altera nada). Se ele recusar porque o anúncio não pode ser editado,
a proposta vira "anúncio novo igual, com os textos novos, e o antigo pausado", e isso aparece para o dono aprovar.
"""
from __future__ import annotations

import re

from haizen.googleads import api

ANUNCIO = r"customers/(\d+)/adGroupAds/\d+~\d+"
CONJUNTO = r"customers/(\d+)/assetGroups/\d+"
# tipo: campo na API, nome, textos {nosso: (campo, mínimo, máximo, limite)}, caminhos, e o que copiar se precisar recriar
TIPOS = {
    "RESPONSIVE_SEARCH_AD": {"campo": "responsiveSearchAd", "nome": "Pesquisa", "textos": {"titulos": ("headlines", 3, 15, 30), "descricoes": ("descriptions", 2, 4, 90)},
                             "caminhos": ("path1", "path2"), "copiar": ()},
    "DEMAND_GEN_VIDEO_RESPONSIVE_AD": {"campo": "demandGenVideoResponsiveAd", "nome": "Vídeo (YouTube / Demand Gen)",
                                       "textos": {"titulos": ("headlines", 1, 5, 40), "titulos_longos": ("longHeadlines", 1, 5, 90), "descricoes": ("descriptions", 1, 5, 90)},
                                       "caminhos": ("breadcrumb1", "breadcrumb2"), "copiar": ("videos", "logoImages", "businessName", "callToActions")},
    "DEMAND_GEN_MULTI_ASSET_AD": {"campo": "demandGenMultiAssetAd", "nome": "Imagem (Demand Gen)",
                                  "textos": {"titulos": ("headlines", 1, 5, 40), "descricoes": ("descriptions", 1, 5, 90)}, "caminhos": (),
                                  "copiar": ("marketingImages", "squareMarketingImages", "portraitMarketingImages", "logoImages", "businessName", "callToActionText")},
    "RESPONSIVE_DISPLAY_AD": {"campo": "responsiveDisplayAd", "nome": "Display", "textos": {"titulos": ("headlines", 1, 5, 30), "titulos_longos": ("longHeadline", 1, 1, 90),
                                                                                        "descricoes": ("descriptions", 1, 5, 90)}, "caminhos": (),
                              "copiar": ("marketingImages", "squareMarketingImages", "logoImages", "squareLogoImages", "youtubeVideos", "businessName", "callToActionText",
                                         "mainColor", "accentColor", "allowFlexibleColor", "formatSetting", "pricePrefix", "promoText")},
    "VIDEO_RESPONSIVE_AD": {"campo": "videoResponsiveAd", "nome": "Vídeo", "textos": {"titulos": ("headlines", 1, 5, 40), "titulos_longos": ("longHeadlines", 1, 5, 90),
                                                                                    "descricoes": ("descriptions", 1, 5, 90)}, "caminhos": (), "copiar": None},
}
PMAX = {"nome": "Performance Max", "textos": {"titulos": ("HEADLINE", 3, 15, 30), "titulos_longos": ("LONG_HEADLINE", 1, 5, 90), "descricoes": ("DESCRIPTION", 2, 5, 90)}}
ROTULOS = {"titulos": "títulos", "titulos_longos": "títulos longos", "descricoes": "descrições"}
CHAVES = ("titulos", "titulos_longos", "descricoes", "caminho1", "caminho2", "url_final")


def _cobra(nome: str) -> str:
    return re.sub(r"(?<!^)([A-Z])", lambda m: "_" + m[1].lower(), nome)


def _lista(x) -> list:
    return x if isinstance(x, list) else [x] if x else []


def textos(ad: dict) -> dict:
    t = TIPOS.get(ad.get("type") or "RESPONSIVE_SEARCH_AD")
    if not t:
        return {}
    r = ad.get(t["campo"]) or {}
    out = {k: [x.get("text") or "" for x in _lista(r.get(campo))] for k, (campo, *_lim) in t["textos"].items()}
    for k, campo in zip(("caminho1", "caminho2"), t["caminhos"]):
        out[k] = r.get(campo) or ""
    return {**out, "url_final": (ad.get("finalUrls") or [""])[0]}


def _consulta(tipo: str, onde: str, completo: bool = False) -> str:
    t = TIPOS[tipo]
    campos = [c for c, *_l in t["textos"].values()] + list(t["caminhos"]) + (list(t["copiar"] or ()) if completo else [])
    extra = ", ad_group_ad.ad.name, ad_group_ad.ad.tracking_url_template, ad_group_ad.ad.final_url_suffix, ad_group.resource_name" if completo else ""
    lidos = ", ".join("ad_group_ad.ad." + _cobra(t["campo"]) + "." + _cobra(x) for x in campos)
    return (f"SELECT ad_group_ad.resource_name, ad_group_ad.status, ad_group_ad.ad_strength, ad_group_ad.policy_summary.approval_status, ad_group_ad.ad.id, "
            f"ad_group_ad.ad.type, ad_group_ad.ad.final_urls, {lidos}, "
            f"campaign.name, campaign.status, ad_group.name{extra} FROM ad_group_ad WHERE ad_group_ad.ad.type = '{tipo}' AND {onde}")


def listar(c: dict, campanha: str = "") -> dict:
    """Todos os anúncios como estão AGORA. O que não dá para trocar daqui também aparece, com o tipo."""
    vivos = "ad_group_ad.status != 'REMOVED' AND ad_group.status != 'REMOVED' AND campaign.status != 'REMOVED'"
    resumo = api.gaql(c, f"SELECT ad_group_ad.resource_name, ad_group_ad.ad.type, ad_group_ad.status, campaign.name, ad_group.name FROM ad_group_ad WHERE {vivos}")
    tipos = {((l.get("adGroupAd") or {}).get("ad") or {}).get("type") for l in resumo}
    out, avisos, lidos = [], [], set()
    for tipo in TIPOS:
        if tipo not in tipos:
            continue
        try:
            linhas = api.gaql(c, _consulta(tipo, vivos))
        except api.ErroGoogleAds as e:
            avisos.append(f"não li os textos de {TIPOS[tipo]['nome']}: {str(e)[:200]}")
            continue
        for l in linhas:
            a = l.get("adGroupAd") or {}
            lidos.add(a.get("resourceName"))
            out.append({"recurso": a.get("resourceName"), "tipo": TIPOS[tipo]["nome"], "da_para_trocar": True, "campanha": (l.get("campaign") or {}).get("name"),
                        "campanha_status": (l.get("campaign") or {}).get("status"), "grupo": (l.get("adGroup") or {}).get("name"), "status": a.get("status"),
                        "forca": a.get("adStrength"), "aprovacao": (a.get("policySummary") or {}).get("approvalStatus"), **textos(a.get("ad") or {})})
    for l in resumo:
        a = l.get("adGroupAd") or {}
        if a.get("resourceName") not in lidos:
            out.append({"recurso": a.get("resourceName"), "tipo": (a.get("ad") or {}).get("type"), "da_para_trocar": False, "status": a.get("status"),
                        "campanha": (l.get("campaign") or {}).get("name"), "grupo": (l.get("adGroup") or {}).get("name")})
    try:
        out += _pmax(c)
    except api.ErroGoogleAds as e:
        avisos.append(f"não li o Performance Max: {str(e)[:200]}")
    if campanha:
        out = [x for x in out if campanha.lower() in str(x.get("campanha") or "").lower()]
    return {"anuncios": out[:80], "avisos": avisos}


def _pmax(c: dict, recurso: str = "") -> list[dict]:
    onde = f" AND asset_group.resource_name = '{recurso}'" if recurso else ""
    linhas = api.gaql(c, f"""SELECT asset_group.resource_name, asset_group.name, asset_group.status, asset_group.final_urls, asset_group_asset.resource_name,
        asset_group_asset.field_type, asset.text_asset.text, campaign.name, campaign.status FROM asset_group_asset
        WHERE asset_group_asset.status != 'REMOVED' AND asset_group.status != 'REMOVED' AND campaign.status != 'REMOVED'
        AND asset_group_asset.field_type IN ('HEADLINE', 'LONG_HEADLINE', 'DESCRIPTION'){onde}""")
    grupos: dict = {}
    de = {v[0]: k for k, v in PMAX["textos"].items()}
    for l in linhas:
        g, a = l.get("assetGroup") or {}, l.get("assetGroupAsset") or {}
        x = grupos.setdefault(g.get("resourceName"), {
            "recurso": g.get("resourceName"), "tipo": PMAX["nome"], "da_para_trocar": True, "campanha": (l.get("campaign") or {}).get("name"),
            "campanha_status": (l.get("campaign") or {}).get("status"), "grupo": g.get("name"), "status": g.get("status"),
            "titulos": [], "titulos_longos": [], "descricoes": [], "_ligacoes": {}})
        chave, texto = de.get(a.get("fieldType")), ((l.get("asset") or {}).get("textAsset") or {}).get("text") or ""
        if chave and texto:
            x[chave].append(texto)
            x["_ligacoes"][(chave, texto)] = a.get("resourceName")
    if recurso:
        return list(grupos.values())
    return [{k: v for k, v in x.items() if k != "_ligacoes"} for x in grupos.values()]


def validar(det: dict) -> dict:
    """Só o que veio muda. Lista nova substitui a lista inteira (é assim que o Google faz)."""
    d = {k: det[k] for k in ("recurso", "antes", "campanha_nome", "grupo", "especie", "recriar") if k in det}
    d["recurso"] = str(d.get("recurso") or "")
    if not re.fullmatch(f"{ANUNCIO}|{CONJUNTO}", d["recurso"]):
        raise ValueError("recurso do anúncio inválido (pegue em googleads_anuncios)")
    esp = PMAX if "/assetGroups/" in d["recurso"] else TIPOS.get(d.get("especie") or "")
    erros: list = []
    for k, rotulo in ROTULOS.items():
        if det.get(k) is None:
            continue
        itens = [re.sub(r"\s+", " ", str(t)).strip() for t in _lista(det[k]) if str(t).strip()]
        d[k] = itens
        if len({t.lower() for t in itens}) < len(itens):
            erros.append(f"{rotulo} repetidos (o Google recusa)")
        if not esp:
            continue
        if k not in esp["textos"]:
            erros.append(f"anúncio de {esp['nome']} não tem {rotulo}")
            continue
        _campo, minimo, maximo, limite = esp["textos"][k]
        # texto que já estava no ar passa, mesmo fora do padrão: quem manda no que existe é o Google
        ja = set((det.get("antes") or {}).get(k) or [])
        longos = [t for t in itens if len(t) > limite and t not in ja]
        if not minimo <= len(itens) <= maximo:
            erros.append(f"{rotulo}: de {minimo} a {maximo} em {esp['nome']}")
        if longos:
            erros.append(f"{rotulo} passam de {limite} caracteres: " + " | ".join(longos[:3]))
    for k in ("caminho1", "caminho2"):
        if det.get(k) is not None:
            d[k] = re.sub(r"\s+", "-", str(det[k]).strip())
            if len(d[k]) > 15:
                erros.append(f"{k} passa de 15 caracteres")
    if d.get("caminho2") and "caminho1" in d and not d["caminho1"]:
        erros.append("caminho2 precisa do caminho1")
    if det.get("url_final"):
        d["url_final"] = str(det["url_final"]).strip()
        if not re.fullmatch(r"https?://[^\s]+\.[^\s]+", d["url_final"]):
            erros.append("url_final inválida (link completo, com https://)")
    if erros:
        raise ValueError("o Google recusaria: " + "; ".join(erros))
    if not any(k in d for k in CHAVES):
        raise ValueError("faltaram os textos novos")
    return d


def _atual(c: dict, recurso: str, completo: bool = False) -> dict:
    m = re.fullmatch(ANUNCIO, recurso) or re.fullmatch(CONJUNTO, recurso)
    if not m or m[1] != str(c["id"]):
        raise ValueError("anúncio não encontrado nesta conta")
    if "/assetGroups/" in recurso:
        g = _pmax(c, recurso)
        if not g:
            raise ValueError("este grupo de recursos não existe mais no Google Ads")
        return g[0]
    onde = f"ad_group_ad.resource_name = '{recurso}'"
    base = api.gaql(c, f"SELECT ad_group_ad.resource_name, ad_group_ad.status, ad_group_ad.ad.type FROM ad_group_ad WHERE {onde}")
    a = (base[0].get("adGroupAd") if base else {}) or {}
    if not a or a.get("status") == "REMOVED":
        raise ValueError("este anúncio não existe mais no Google Ads")
    tipo = (a.get("ad") or {}).get("type")
    if tipo not in TIPOS:
        raise ValueError(f"anúncio do tipo {tipo} não dá para trocar daqui; mude no Google Ads")
    linhas = api.gaql(c, _consulta(tipo, onde, completo))
    if not linhas:
        raise ValueError("este anúncio não existe mais no Google Ads")
    return linhas[0]


def _antes(atual: dict) -> dict:
    if "_ligacoes" in atual:
        return {k: list(atual[k]) for k in PMAX["textos"]}
    return textos(atual["adGroupAd"]["ad"])


def completar(c: dict, det: dict) -> dict:
    """Guarda como o anúncio está agora, completa o que não muda e confere com o Google (sem alterar nada)."""
    atual = _atual(c, det["recurso"])
    antes = _antes(atual)
    pmax = "_ligacoes" in atual
    d = {k: v for k, v in det.items() if k != "recriar"}
    d.update(antes=antes, especie="PMAX" if pmax else atual["adGroupAd"]["ad"].get("type"),
             campanha_nome=(atual.get("campanha") if pmax else (atual.get("campaign") or {}).get("name")) or "",
             grupo=(atual.get("grupo") if pmax else (atual.get("adGroup") or {}).get("name")) or "")
    if pmax and any(k in d for k in ("caminho1", "caminho2", "url_final")):
        raise ValueError("no Performance Max dá para trocar títulos, títulos longos e descrições; o link, mude no Google Ads")
    if [k for k in CHAVES if k in d and k not in antes]:
        validar(d)                                            # explica qual campo esse tipo não tem
        raise ValueError(f"esse tipo de anúncio não tem: {', '.join(k for k in CHAVES if k in d and k not in antes)}")
    d = validar({**antes, **d})
    if all(d.get(k, v) == v for k, v in antes.items()):
        raise ValueError("os textos são iguais aos que já estão no anúncio")
    try:
        _enviar(c, d, atual, provar=True)
    except api.ErroGoogleAds as e:
        if pmax or not _nao_edita(str(e)) or TIPOS[d["especie"]]["copiar"] is None:
            raise ValueError(f"o Google não aceita esta troca: {e}") from None
        d["recriar"] = True
        try:
            _enviar(c, d, _atual(c, d["recurso"], completo=True), provar=True)
        except api.ErroGoogleAds as e2:
            raise ValueError(f"o Google não deixa editar este anúncio nem criar um igual por aqui: {e2}") from None
    return d


def _nao_edita(erro: str) -> bool:
    return bool(re.search(r"IMMUTABLE|cannot be modified|CANNOT_MODIFY|OPERATION_NOT_PERMITTED|not mutable", erro, re.I))


def trocar(c: dict, det: dict) -> dict:
    atual = _atual(c, det["recurso"], completo=bool(det.get("recriar")))
    agora = _antes(atual)
    if det.get("antes") != agora:
        det["antes"] = agora
        raise ValueError('o anúncio foi mudado no Google Ads depois desta proposta. Atualizei o "antes": confira e aprove de novo se ainda quiser')
    return _enviar(c, det, atual)


def _com_fixos(velhos, novos: list[str]) -> list[dict]:
    """Texto que continua mantém a posição fixada."""
    fixos = {x.get("text"): x.get("pinnedField") for x in _lista(velhos)}
    return [{"text": t, **({"pinnedField": fixos[t]} if fixos.get(t) not in (None, "UNSPECIFIED", "UNKNOWN") else {})} for t in novos]


def _enviar(c: dict, det: dict, atual: dict, provar: bool = False) -> dict:
    if "_ligacoes" in atual:
        return api.mutate_tudo(c, _ops_pmax(c, det, atual), provar=provar)
    ad = atual["adGroupAd"]["ad"]
    t, agora = TIPOS[ad["type"]], textos(ad)
    velho, novo, mascara = ad.get(t["campo"]) or {}, {}, []
    for k, (campo, _mi, maximo, _li) in t["textos"].items():
        if det.get(k) and det[k] != agora[k]:
            itens = _com_fixos(velho.get(campo), det[k])
            novo[campo] = itens[0] if campo == "longHeadline" else itens
            mascara.append(f"{t['campo']}.{campo}")
    for k, campo in zip(("caminho1", "caminho2"), t["caminhos"]):
        if k in det and det[k] != agora[k]:
            novo[campo] = det[k]
            mascara.append(f"{t['campo']}.{campo}")
    link = det.get("url_final") if det.get("url_final") and det["url_final"] != agora["url_final"] else ""
    if not mascara and not link:
        raise ValueError("os textos são iguais aos que já estão no anúncio")
    if det.get("recriar"):
        return _recriar(c, atual, t, novo, link, provar)
    corpo = {"resourceName": f"customers/{c['id']}/ads/{ad['id']}"}
    if novo:
        corpo[t["campo"]] = novo
    if link:
        corpo["finalUrls"] = [link]
        mascara.append("finalUrls")
    return api.mutate(c, "ads", [{"update": corpo, "updateMask": ",".join(mascara)}], provar=provar)


def _limpo(x):
    """Tira do que o Google devolveu os campos só de leitura (revisão, desempenho)."""
    if isinstance(x, list):
        return [_limpo(i) for i in x]
    if isinstance(x, dict):
        if x.get("asset"):
            return {"asset": x["asset"]}
        return {k: x[k] for k in ("text", "pinnedField") if x.get(k) and x[k] != "UNSPECIFIED"}
    return x


def _recriar(c: dict, atual: dict, t: dict, novo: dict, link: str, provar: bool) -> dict:
    a, ad = atual["adGroupAd"], atual["adGroupAd"]["ad"]
    velho = ad.get(t["campo"]) or {}
    campos = [x for x, *_l in t["textos"].values()] + list(t["caminhos"]) + list(t["copiar"])
    corpo = {k: _limpo(velho[k]) for k in campos if velho.get(k) not in (None, "", [], {})}
    corpo.update(novo)
    corpo = {k: v for k, v in corpo.items() if v != ""}
    criado = {"finalUrls": [link] if link else ad.get("finalUrls") or [], t["campo"]: corpo}
    for k in ("name", "trackingUrlTemplate", "finalUrlSuffix"):
        if ad.get(k):
            criado[k] = ad[k]
    r = api.mutate_tudo(c, [
        {"adGroupAdOperation": {"create": {"adGroup": atual["adGroup"]["resourceName"], "status": a.get("status") or "PAUSED", "ad": criado}}},
        {"adGroupAdOperation": {"update": {"resourceName": a["resourceName"], "status": "PAUSED"}, "updateMask": "status"}}], provar=provar)
    return r


def _ops_pmax(c: dict, det: dict, atual: dict) -> list[dict]:
    ops, n = [], 0
    for k, (tipo, *_l) in PMAX["textos"].items():
        for t in [x for x in det.get(k) or atual[k] if x not in atual[k]]:
            n += 1
            rn = f"customers/{c['id']}/assets/-{n}"
            ops.append({"assetOperation": {"create": {"resourceName": rn, "textAsset": {"text": t}}}})
            ops.append({"assetGroupAssetOperation": {"create": {"assetGroup": atual["recurso"], "asset": rn, "fieldType": tipo}}})
    for k in PMAX["textos"]:
        for t in [x for x in atual[k] if x not in (det.get(k) or atual[k])]:
            ops.append({"assetGroupAssetOperation": {"remove": atual["_ligacoes"][(k, t)]}})
    if not ops:
        raise ValueError("os textos são iguais aos que já estão no anúncio")
    return ops

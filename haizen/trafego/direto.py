"""O que o Atlas faz no Meta Ads sozinho, por código, depois da sua aprovação (sem gastar Claude).

Cobre o caso padrão: pausar, reativar, mudar orçamento e subir criativos num conjunto que já roda.
Três regras:
1. lê o item antes e confere depois; se o que está no Meta não é o que você aprovou, não altera;
2. o que foge do padrão levanta `ForaDoPadrao` ANTES de qualquer alteração, e o gestor (Claude) assume;
3. depois da primeira alteração ninguém mais assume: o que já foi criado fica anotado na proposta e
   "tentar de novo" continua dali, sem duplicar anúncio.
Tudo o que é criado nasce PAUSADO; só é ativado se você escolheu publicar já ativo.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import unicodedata
import urllib.parse
from pathlib import Path

from haizen.trafego import envio

TIPOS = ("pausar", "reativar", "orcamento", "subir_criativo")
MOEDAS = {"BRL", "USD", "EUR", "GBP", "ARS", "MXN", "CAD", "AUD"}          # as que a API trata em centavos
CTAS = {"LEARN_MORE", "SHOP_NOW", "SIGN_UP", "CONTACT_US", "BOOK_TRAVEL", "BUY_NOW", "GET_OFFER", "GET_QUOTE", "SUBSCRIBE",
        "DOWNLOAD", "ORDER_NOW", "APPLY_NOW", "SEE_MENU", "WATCH_MORE", "GET_DIRECTIONS", "SEE_MORE"}
_APAGADOS = ("DELETED", "ARCHIVED")
FEITO = "Feito direto pelo Atlas, sem usar o Claude."
PAUSA_CONFERIR = 2.0


class ForaDoPadrao(Exception):
    """Nada foi alterado ainda: o gestor pode assumir."""


class NaoFeito(Exception):
    """Parou com uma explicação para o dono; o gestor NÃO assume."""


def ligado() -> bool:
    return os.environ.get("HAIZEN_TRAFEGO_DIRETO", "1") != "0"


# ── API ─────────────────────────────────────────────────────────────────────
def _token() -> str:
    tk = envio.token()
    if not tk:
        raise NaoFeito("sem token do Meta Ads: cadastre em Tráfego → Configurar")
    return tk


def _get(caminho: str, **params) -> dict:
    params = {k: json.dumps(v) if isinstance(v, (dict, list)) else v for k, v in params.items()}
    return envio._http("GET", f"{envio.GRAPH}/{caminho}?" + urllib.parse.urlencode({**params, "access_token": _token()}), timeout=60)


def _post(caminho: str, **params) -> dict:
    params = {k: json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v) for k, v in params.items()}
    return envio._http("POST", f"{envio.GRAPH}/{caminho}", urllib.parse.urlencode({**params, "access_token": _token()}).encode(),
                       {"Content-Type": "application/x-www-form-urlencoded"}, timeout=120)


def _ler(oid: str, campos: str) -> dict:
    """Leitura de antes: se falhar, nada foi mexido."""
    try:
        return _get(str(oid), fields=campos)
    except envio.ErroEnvio as e:
        if "token" in str(e).lower():
            raise NaoFeito(str(e)) from None
        raise ForaDoPadrao(f"não consegui ler o item no Meta: {e}") from None
    except OSError as e:
        raise ForaDoPadrao(f"não consegui ler o item no Meta: {e}") from None


def _plano(t: str) -> str:
    t = unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "", t)


def _conferir_alvo(a: dict, x: dict) -> None:
    """É mesmo o item que o dono viu na proposta?"""
    if str(x.get("account_id") or "") != str(a["conta_id"]).removeprefix("act_"):
        raise NaoFeito(f"o item {a['alvo_id']} não é da conta {a.get('conta_nome') or a['conta_id']}: nada foi alterado")
    if x.get("status") in _APAGADOS or x.get("effective_status") in _APAGADOS:
        raise NaoFeito(f"\"{x.get('name')}\" está arquivado ou apagado no Meta: nada foi alterado")
    prop, real = _plano(a.get("alvo_nome")), _plano(x.get("name"))
    if prop and real and prop not in real and real not in prop:
        raise ForaDoPadrao(f"o nome na proposta (\"{a['alvo_nome']}\") não bate com o do Meta (\"{x.get('name')}\")")


def _reler(oid: str, campos: str, certo) -> dict:
    """O Meta pode levar uns segundos para mostrar a mudança."""
    x = {}
    for i in range(4):
        if i:
            time.sleep(PAUSA_CONFERIR)
        try:
            x = _get(str(oid), fields=campos)
        except (envio.ErroEnvio, OSError):
            continue
        if certo(x):
            return x
    raise NaoFeito("enviei a mudança, mas não consegui confirmar que ela valeu: confira no Gerenciador de Anúncios"
                   + (f" (o Meta mostra: {json.dumps({k: v for k, v in x.items() if k != 'account_id'}, ensure_ascii=False)[:300]})" if x else ""))


def _alterar(oid: str, **campos) -> None:
    """Escreve. Se a resposta se perder no caminho, a releitura diz se valeu."""
    try:
        _post(str(oid), **campos)
    except envio.ErroEnvio as e:
        if "sem conexão" not in str(e):
            raise NaoFeito(f"o Meta recusou: {e}") from None
    except OSError:
        pass


# ── pausar, reativar, orçamento ─────────────────────────────────────────────
def _status(a: dict, novo: str) -> str:
    campos = "id,name,account_id,status,effective_status"
    x = _ler(a["alvo_id"], campos)
    _conferir_alvo(a, x)
    ja = x.get("status") == novo
    if not ja:
        _alterar(a["alvo_id"], status=novo)
        x = _reler(a["alvo_id"], campos, lambda y: y.get("status") == novo)
    if novo == "PAUSED":
        return f"\"{x.get('name')}\" " + ("já estava pausado" if ja else "foi pausado e conferido") + "."
    acima = {"CAMPAIGN_PAUSED": "a campanha", "ADSET_PAUSED": "o conjunto"}.get(x.get("effective_status"))
    return (f"\"{x.get('name')}\" " + ("já estava ativo" if ja else "foi reativado e conferido") + "."
            + (f" Atenção: {acima} acima dele está em pausa, então ele ainda não roda." if acima else ""))


def reais(t) -> float | None:
    """"R$ 1.250,50", "50", "50.5", "60/dia" → número; qualquer dúvida → None."""
    m = re.fullmatch(r"\s*(?:R\$)?\s*(\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+(?:[.,]\d{1,2})?)\s*(?:reais)?\s*(?:/|por|ao)?\s*(?:dia|di[áa]rio)?\s*", str(t or ""), re.I)
    if not m:
        return None
    n = m[1]
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?", n):
        n = n.replace(".", "")
    return float(n.replace(",", "."))


def _brl(v: float) -> str:
    return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _orcamento(a: dict, moeda: str) -> str:
    de, para = reais(a.get("de")), reais(a.get("para"))
    if de is None or not para or (moeda or "BRL").upper() not in MOEDAS or a.get("nivel") not in ("campanha", "conjunto"):
        raise ForaDoPadrao("o valor, a moeda ou o nível do orçamento não está no formato padrão")
    campos = "id,name,account_id,status,effective_status,daily_budget,lifetime_budget"
    x = _ler(a["alvo_id"], campos)
    _conferir_alvo(a, x)
    tipos = [k for k in ("daily_budget", "lifetime_budget") if int(x.get(k) or 0) > 0]
    if len(tipos) != 1:
        raise ForaDoPadrao("o orçamento não fica neste nível (está na campanha ou nos conjuntos)")
    k, alvo = tipos[0], round(para * 100)
    atual, nome = int(x[k]), "diário" if tipos[0] == "daily_budget" else "vitalício"
    if atual == alvo:
        return f"O orçamento {nome} de \"{x.get('name')}\" já era {_brl(para)}."
    if abs(atual / 100 - de) >= 1:
        raise NaoFeito(f"não alterei: o orçamento {nome} de \"{x.get('name')}\" está em {_brl(atual / 100)}, e a proposta dizia "
                       f"{_brl(de)}. Alguém mudou depois da análise; para mudar mesmo assim, responda nesta proposta")
    _alterar(a["alvo_id"], **{k: alvo})
    _reler(a["alvo_id"], campos, lambda y: int(y.get(k) or 0) == alvo)
    return f"Orçamento {nome} de \"{x.get('name')}\" mudou de {_brl(atual / 100)} para {_brl(para)} e foi conferido."


# ── subir criativos ─────────────────────────────────────────────────────────
def _assinatura(p: dict, base: dict) -> str:
    return hashlib.sha1(json.dumps([p.get(k) for k in ("texto_principal", "titulo", "descricao", "cta", "image_hash", "image_url", "video_id")]
                                   + [base[k] for k in ("adset", "page", "link", "whats", "ig")], ensure_ascii=False).encode()).hexdigest()[:16]


def _modelo_do_conjunto(a: dict, d: dict) -> dict:
    """Página, Instagram e destino, conferidos com o conjunto e com os anúncios que já rodam nele."""
    x = _ler(a["alvo_id"], "id,name,account_id,status,effective_status,destination_type,is_dynamic_creative,promoted_object")
    _conferir_alvo(a, x)
    if x.get("is_dynamic_creative") or (x.get("promoted_object") or {}).get("product_set_id"):
        raise ForaDoPadrao("o conjunto é de catálogo ou de criativo dinâmico")
    tipo = x.get("destination_type") or "UNDEFINED"
    if tipo not in ("UNDEFINED", "WEBSITE", "WHATSAPP"):
        raise ForaDoPadrao(f"o destino do conjunto é {tipo}")
    ads = _ler(f"{a['alvo_id']}/ads", "id,name,status,creative{id,object_story_spec}").get("data") or []
    specs = [((y.get("creative") or {}).get("object_story_spec") or {}) for y in ads if y.get("status") not in _APAGADOS]
    page = str(d.get("page_id") or "").strip()
    specs = [s for s in specs if s.get("page_id") and (not page or str(s["page_id"]) == page)]
    page = page or (str(specs[0]["page_id"]) if len({s["page_id"] for s in specs}) == 1 else "")
    if not page.isdigit():
        raise ForaDoPadrao("não está claro qual Página usar")
    igs = {str(s.get("instagram_user_id") or s.get("instagram_actor_id") or "") for s in specs} - {""}
    ig = str(d.get("instagram_id") or "").strip() or (igs.pop() if len(igs) == 1 else "")
    if ig and not ig.isdigit():
        raise ForaDoPadrao("o Instagram da proposta não é um id")
    destino = str(d.get("destino") or "").strip()
    whats = tipo == "WHATSAPP"
    if whats:
        modelo = any(((s.get("link_data") or s.get("video_data") or {}).get("call_to_action") or {}).get("type") == "WHATSAPP_MESSAGE" for s in specs)
        if not modelo or (re.match(r"https?://", destino) and not re.search(r"wa\.me|whatsapp\.com", destino)):
            raise ForaDoPadrao("o conjunto leva ao WhatsApp e não há um anúncio igual para confirmar a configuração")
        if any((s.get("link_data") or s.get("video_data") or {}).get("page_welcome_message") for s in specs):
            raise ForaDoPadrao("os anúncios do conjunto têm mensagem de boas-vindas própria")
        link = "https://api.whatsapp.com/send"
    else:
        if not re.fullmatch(r"https?://[^\s]+\.[^\s]+", destino) or re.search(r"wa\.me|whatsapp\.com|m\.me/", destino):
            raise ForaDoPadrao("o destino da proposta não é o link de um site")
        link = destino
    return {"adset": str(a["alvo_id"]), "nome": x.get("name"), "page": page, "ig": ig, "link": link, "whats": whats, "ads": ads,
            "parado": x.get("effective_status") not in ("ACTIVE", "IN_PROCESS", None)}


def _spec(p: dict, base: dict) -> dict:
    valor = {"app_destination": "WHATSAPP"} if base["whats"] else {"link": base["link"]}
    cta = {"type": "WHATSAPP_MESSAGE" if base["whats"] else p["cta"], "value": valor}
    texto, titulo, desc = p["texto_principal"], p.get("titulo"), p.get("descricao")
    if p.get("video_id"):
        valor["link"] = base["link"]
        dados, chave = {"video_id": p["video_id"], "image_url": p["thumbnail_url"], "message": texto, "title": titulo, "link_description": desc}, "video_data"
    else:
        dados, chave = {"link": base["link"], "message": texto, "name": titulo, "description": desc, "image_hash": p.get("image_hash"),
                        "picture": None if p.get("image_hash") else p.get("image_url")}, "link_data"
    spec = {"page_id": base["page"], chave: {**{k: v for k, v in dados.items() if v}, "call_to_action": cta}}
    if base["ig"]:
        spec["instagram_user_id"] = base["ig"]
    return spec


def _subir(a: dict, d: dict, guardar) -> str:
    pecas = d.get("pecas") or []
    if not pecas or len(pecas) > 10:
        raise ForaDoPadrao("a proposta não traz a lista de peças")
    base = _modelo_do_conjunto(a, d)
    for p in pecas:
        p["cta"] = str(p.get("cta") or d.get("cta") or "").strip().upper()
        if not str(p.get("texto_principal") or "").strip() or not (p.get("image_hash") or p.get("image_url") or p.get("video_id")):
            raise ForaDoPadrao("falta o texto ou a mídia de uma peça")
        if p.get("video_id") and not p.get("thumbnail_url"):
            raise ForaDoPadrao("o vídeo ainda não tem capa")
        if (p["cta"] not in ("", "WHATSAPP_MESSAGE")) if base["whats"] else (p["cta"] not in CTAS):
            raise ForaDoPadrao(f"o botão {p['cta'] or '(vazio)'} não é o padrão deste conjunto")
        feito = p.get("feito") or {}
        if feito.get("ad_id") and feito.get("assinatura") != _assinatura(p, base):
            raise NaoFeito(f"a peça {Path(str(p.get('arquivo'))).name} já virou o anúncio {feito['ad_id']} com o texto antigo: apague esse "
                           "anúncio pausado no Gerenciador e faça uma proposta nova só com ela")
    act, criados = envio._act(a["conta_id"]), []
    for p in pecas:
        nome, ass = Path(str(p.get("arquivo"))).name, _assinatura(p, base)
        feito = p.get("feito") if (p.get("feito") or {}).get("assinatura") == ass else {"assinatura": ass}
        p["feito"] = feito
        try:
            if not feito.get("creative_id"):
                feito["creative_id"] = str(_post(f"{act}/adcreatives", name=nome, object_story_spec=_spec(p, base))["id"])
                guardar(d)
            if not feito.get("ad_id"):
                # Uma tentativa anterior pode ter criado e perdido a resposta: procura pelo criativo, que é único.
                igual = next((y for y in base["ads"] if str((y.get("creative") or {}).get("id")) == feito["creative_id"]), None)
                feito["ad_id"] = str(igual["id"] if igual else _post(f"{act}/ads", name=nome, adset_id=base["adset"], status="PAUSED",
                                                                      creative={"creative_id": feito["creative_id"]})["id"])
                guardar(d)
        except (envio.ErroEnvio, OSError, KeyError) as e:
            certo = isinstance(e, envio.ErroEnvio) and not re.search(r"sem conexão|token|permiss", str(e), re.I)
            if certo and not criados and not any((q.get("feito") or {}).get("ad_id") for q in pecas):
                p["feito"] = {}
                guardar(d)
                raise ForaDoPadrao(f"o Meta recusou a configuração padrão ({e})") from None
            prontos = f" Já ficaram prontos (pausados): {', '.join(criados)}." if criados else ""
            raise NaoFeito(f"parei na peça {nome}: {e}.{prontos} \"Tentar de novo\" continua daqui, sem duplicar") from None
        criados.append(nome)
    alvo = "ACTIVE" if a.get("ativar") else "PAUSED"
    for p in pecas:
        oid = p["feito"]["ad_id"]
        if alvo == "ACTIVE":
            _alterar(oid, status="ACTIVE")
        _reler(oid, "id,name,status,adset_id", lambda y: y.get("status") == alvo and str(y.get("adset_id")) == base["adset"])
    n = len(pecas)
    lista = ", ".join(f"{Path(str(p.get('arquivo'))).name} ({p['feito']['ad_id']})" for p in pecas)
    fim = ("Estão ativos; o Meta ainda faz a revisão dele antes de rodar." if a.get("ativar") else
           "Estão pausados: revise e ative no Gerenciador.")
    if a.get("ativar") and base["parado"]:
        fim += " Atenção: o conjunto ou a campanha está em pausa, então eles ainda não rodam."
    return f"{n} anúncio{'s' if n > 1 else ''} criado{'s' if n > 1 else ''} e conferido{'s' if n > 1 else ''} em \"{base['nome']}\": {lista}. {fim}"


def aplicar(a: dict, detalhes: dict, moeda: str = "BRL", guardar=lambda d: None) -> str:
    """Aplica a mudança aprovada e devolve o que foi feito. Ver as exceções no topo."""
    if not ligado() or a["tipo"] not in TIPOS or not str(a.get("alvo_id") or "").isdigit():
        raise ForaDoPadrao("tipo de mudança que o gestor aplica")
    if "RESPOSTA DO DONO" in (a.get("resultado") or ""):
        raise ForaDoPadrao("o dono respondeu com uma instrução")
    if a["tipo"] == "subir_criativo":
        if a.get("resultado") and not detalhes.get("direto"):
            raise ForaDoPadrao("a tentativa anterior foi do gestor: ele sabe o que já criou")
        detalhes["direto"] = True
        try:
            feito = _subir(a, detalhes, guardar)
        except ForaDoPadrao:
            detalhes.pop("direto", None)
            guardar(detalhes)
            raise
    elif a["tipo"] == "orcamento":
        feito = _orcamento(a, moeda)
    else:
        feito = _status(a, "PAUSED" if a["tipo"] == "pausar" else "ACTIVE")
    return f"{feito} {FEITO}"

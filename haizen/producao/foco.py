"""Mantém a pesquisa de referências no assunto do pedido.

O agente traduzia o pedido para buscas soltas em inglês ("menswear summer sale instagram ad layout") e
recebia pacotes de modelos do mundo inteiro. Aqui a ocasião (Natal, ano novo...) sai do pedido por
código e entra em toda busca; busca em inglês, comprida ou em excesso é devolvida com o exemplo certo.
"""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

OCASIOES = {
    "natal": r"\bnatal\b|\bnatalin[oa]s?\b|\bchristmas\b|\bxmas\b|papai noel", "ano novo": r"\bano novo\b|\breveillon\b|\bnew year\b|\bvirada do ano\b",
    "black friday": r"\bblack ?friday\b", "dia das maes": r"\bdia das? maes?\b|\bmother'?s day\b", "dia dos pais": r"\bdia dos? pais?\b|\bfather'?s day\b",
    "dia dos namorados": r"\bdia dos namorados\b|\bvalentine'?s?\b", "dia das criancas": r"\bdia das criancas\b", "pascoa": r"\bpascoa\b|\beaster\b",
    "carnaval": r"\bcarnaval\b", "festa junina": r"\bfesta junina\b|\bsao joao\b|\bjunin[oa]s?\b", "dia da mulher": r"\bdia da mulher\b|\bdia das mulheres\b",
    "dia do cliente": r"\bdia do cliente\b", "dia do consumidor": r"\bdia do consumidor\b", "volta as aulas": r"\bvolta as aulas\b", "halloween": r"\bhalloween\b",
    "outubro rosa": r"\boutubro rosa\b", "novembro azul": r"\bnovembro azul\b", "copa do mundo": r"\bcopa do mundo\b", "aniversario": r"\baniversario d[aeo]\b",
}
_BONITO = {"dia das maes": "dia das mães", "dia das criancas": "dia das crianças", "pascoa": "páscoa", "aniversario": "aniversário", "festa junina": "festa junina"}
_INGLES = {"ad", "ads", "layout", "sale", "summer", "winter", "fashion", "menswear", "womenswear", "clothing", "shirt", "shirts", "campaign", "minimal", "product",
           "typography", "creative", "luxury", "restaurant", "food", "travel", "agency", "background", "holiday", "store", "advertising", "inspiration", "modern", "bold",
           "and", "with", "for", "the", "of", "clean", "men", "women", "brand", "photography", "christmas", "new", "year"}
MAX_PALAVRAS, MAX_BUSCAS = 7, 4


def _plano(t: str) -> str:
    return unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()


def ocasioes(texto: str) -> list[str]:
    """As datas citadas no pedido, na ordem em que aparecem."""
    t = _plano(texto)
    achadas = []
    for nome, er in OCASIOES.items():
        m = re.search(er, t)
        if m and not (nome == "natal" and _e_a_cidade(t)):
            achadas.append((m.start(), _BONITO.get(nome, nome)))
    return [n for _, n in sorted(achadas)]


def _e_a_cidade(t: str) -> bool:
    if re.search(r"feliz natal|natalin|papai noel|christmas|\b(?:de|do|no|pro) natal\b(?!\s*[/(-]?\s*rn\b)", t):
        return False
    return bool(re.search(r"\bnatal\s*[/(,-]?\s*(?:rn\b|rio grande)", t)
                or re.search(r"\b(?:viagem|pacotes?|voos?|passage(?:m|ns)|hotel|pousada|praias?|excursao)\b[^.\n]{0,40}\b(?:para|pra|em|a) natal\b", t))


def preparar(pedido: str, pasta: Path) -> str:
    """Guarda o foco para a ferramenta de busca e devolve o trecho do CLAUDE.md."""
    oc = ocasioes(pedido)
    alvo = Path(pasta) / "fontes" / "foco.json"
    alvo.parent.mkdir(parents=True, exist_ok=True)
    alvo.write_text(json.dumps({"ocasioes": oc, "buscas": 0}, ensure_ascii=False), encoding="utf-8")
    exemplos = "primeiro SÓ o segmento do cliente (`moda masculina`), depois `social media moda masculina`" + (f", depois com a ocasião (`{oc[0]} moda masculina`)" if oc else "")
    return ("\n\n## Foco do pedido (vem antes de qualquer ideia)\n"
            + (f"OCASIÃO: **{', '.join(oc)}**. Quem vê a peça tem que reconhecer isso em 1 segundo, pela imagem, sem ler.\n" if oc else "")
            + "TEXTO: título com peso e poucas palavras; nenhum texto menor que 24 px numa peça de 1080 px, incluindo condição, "
              "frete e botão. Se não couber, corte texto, não diminua a letra.\n"
              "FUNDO: cenário que conta o assunto (o produto em uso, a loja, a ocasião) ou cor lisa da marca. Parede vazia, sombra de janela e textura "
              "abstrata de banco de imagem não dizem nada: não use. Cor lisa só quando ela faz parte da ideia.\n"
            + "Ordem de importância: 1) o que foi pedido, óbvio e bem feito; 2) a marca do cliente; 3) uma ideia visual própria; 4) o acabamento das referências. "
              "A ideia tem que surpreender E ser entendida na hora: óbvia demais ou estranha demais, troque. Nada de "
              "elemento, cenário ou metáfora que não tenha a ver com o pedido.\n"
              f"Busque referências como uma pessoa buscaria no Pinterest: em português, curto e direto: {exemplos}.\n")


def focar(tema: str, pasta: Path, livre: bool = False, ocasiao: bool = True) -> tuple[str, str]:
    """(tema corrigido, recado para o agente). Tema vazio = não busque; o recado diz como pedir."""
    arq = Path(pasta) / "fontes" / "foco.json"
    try:
        f = json.loads(arq.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        f = {"ocasioes": [], "buscas": 0}
    tema = " ".join((tema or "").split())
    oc = f.get("ocasioes") or []
    exemplo = f"criativo de {oc[0]}" if oc else "criativo camisa polo masculina"
    palavras = re.findall(r"[a-z0-9']+", _plano(tema))
    if len(palavras) > MAX_PALAVRAS or sum(p in _INGLES for p in palavras) >= 2:
        return "", (f"NÃO BUSQUEI \"{tema}\": busca em inglês ou comprida traz modelos sem relação com o pedido. Busque curto e em português, "
                    f"com o que foi pedido. Exemplo: \"{exemplo}\".")
    if f.get("buscas", 0) >= MAX_BUSCAS and not livre:
        return "", ("NÃO BUSQUEI: você já fez as buscas deste trabalho. Escolha entre as que já estão em fontes/referencias as 3 ou 4 mais próximas "
                    "do pedido e siga. (Se o dono pediu outra referência num recado, use a_pedido_do_dono=true.)")
    aviso = ""
    if ocasiao and oc and not any(re.search(OCASIOES[_plano(o)], _plano(tema)) for o in oc):
        tema = f"{tema} {oc[0]}"
        aviso = f"(acrescentei \"{oc[0]}\", que é a ocasião do pedido)\n"
    f["buscas"] = f.get("buscas", 0) + 1
    try:
        arq.parent.mkdir(parents=True, exist_ok=True)
        arq.write_text(json.dumps(f, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    return tema, aviso


_CENARIO_VAZIO = re.compile(r"\bwalls?\b|\bshadows?\b|\btextures?\b|\btextured\b|\bplaster\b|\bstucco\b|\bconcrete\b|\bgradients?\b|\babstract\b|\bblank\b|"
                            r"\bempty\b|\bbackdrops?\b|\bminimal(?:ist)?\b|\bparedes?\b|\bsombras?\b|\btexturas?\b|\bvazi[oa]s?\b|\babstrat[oa]s?\b")
MAX_FOTOS = 3


def foto_permitida(busca: str, pasta: Path) -> str:
    """Vazio = pode buscar no banco de fotos. Senão, o motivo: banco de fotos não é referência nem parede bonita."""
    m = _CENARIO_VAZIO.search(_plano(busca))
    if m:
        return (f"NÃO BUSQUEI \"{busca}\": \"{m.group(0)}\" traz parede, sombra e textura que não contam nada do pedido. Use a foto do cliente, fundo liso na cor da "
                "marca, ou busque uma CENA do assunto (ex.: \"christmas tree lights gifts\", \"open suitcase clothes travel\", \"menswear store interior\").")
    arq = Path(pasta) / "fontes" / "foco.json"
    try:
        f = json.loads(arq.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        f = {"ocasioes": [], "buscas": 0}
    if f.get("fotos", 0) >= MAX_FOTOS:
        return "NÃO BUSQUEI: já foram 3 buscas de foto neste trabalho. Escolha entre as que estão em fontes/fotos, use as do cliente ou fundo liso na cor da marca."
    f["fotos"] = f.get("fotos", 0) + 1
    try:
        arq.parent.mkdir(parents=True, exist_ok=True)
        arq.write_text(json.dumps(f, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    return ""


# ── limpeza do que volta dos sites ──────────────────────────────────────────
_LIXO = re.compile(r"\bmock-?ups?\b|\bbundles?\b|freepik|vecteezy|shutterstock|dreamstime|istock|\bvector\b|\bvetor(?:es)?\b|wallpaper|papel de parede|\bdiy\b|"
                   r"artesanato|\bcroche\b|passo a passo|tutorial|para colorir|coloring|clip ?art|\bfontes? (?:gratis|para)\b|\bmoldes?\b|lembrancinha|\bunha", re.I)
_OUTRO_ALFABETO = re.compile(r"[\u0370-\u03ff\u0400-\u04ff\u0590-\u06ff\u0900-\u0dff\u0e00-\u0fff\u1000-\u109f\u1780-\u17ff\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]")
_VAZIAS = {"criativo", "criativos", "post", "posts", "arte", "artes", "social", "media", "instagram", "de", "da", "do", "para", "com", "e", "anuncio", "design"}


def ordenar(pins: list[dict], tema: str) -> list[dict]:
    """Tira o que não é peça de comunicação e põe na frente o que fala do tema."""
    t = _plano(tema)
    chaves = {p[:5] for p in re.findall(r"[a-z0-9]+", t) if p not in _VAZIAS and len(p) > 2}

    def lixo(p):
        titulo = p.get("titulo") or ""
        m = _LIXO.search(_plano(f"{titulo} {p.get('link') or ''} {p.get('orig') or ''}"))
        return bool(_OUTRO_ALFABETO.search(titulo)) or (m is not None and m.group(0).lower() not in t)
    bons = [p for p in pins if not lixo(p)]
    if len(bons) < 6:                          # sobrou pouco: completa com o resto, no fim
        bons += [p for p in pins if lixo(p)][:6 - len(bons)]

    def pontos(p):
        titulo = _plano(p.get("titulo") or "")
        return sum(any(w.startswith(c) for w in re.findall(r"[a-z0-9]+", titulo)) for c in chaves)
    return sorted(bons, key=lambda p: -pontos(p))   # estável: no empate, a ordem do site

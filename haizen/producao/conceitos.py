"""Layouts de CONCEITO: limpos e bem trabalhados. Cada um é uma ideia visual, não um arranjo de caixas.

A regra: poucos elementos (marca, um gancho, uma linha de apoio, um herói) e UM recurso que faz a imagem dizer a frase.
Servem para qualquer segmento: roupa, prato, destino, clínica, curso, serviço.
"""
from __future__ import annotations

import html as h
import re

MODELOS = {
    "foto-na-palavra": "CONCEITO. A foto só existe DENTRO de uma palavra ou número gigante (2027, MAR, SIM), em fundo claro e vazio. A palavra vira janela. Campos: linhas (1 a 3 pedaços da palavra, ex.: [\"20\",\"27\"]), foto {foto,foco,zoom}, titulo, chamada.",
    "tom-sobre-tom": "CONCEITO. Tudo na cor do produto: fundo, palavra e luz no mesmo tom; o herói se destaca pela matéria, não pelo contraste. Campos: palavra (a cor, o sabor, o nome), recorte, cor_marca (a cor DO PRODUTO), titulo, preco (opcional, discreto), chamada.",
    "duas-metades": "CONCEITO. O mesmo herói atravessa dois mundos: metade dia, metade noite (antes/depois, trabalho/descanso, inverno/verão). Campos: esquerda e direita (uma palavra cada), recorte, titulo, cor_marca (lado escuro), cor_clara (lado claro), chamada.",
    "encaixe": "CONCEITO. Falta uma peça: a silhueta do produto tracejada no vazio e o produto quase chegando nela. Para remarketing, última unidade, vaga, kit que se completa. Campos: recorte (produto inteiro), destaque, titulo, chamada, preco (opcional).",
    "ritmo": "CONCEITO. Repetição com uma quebra: grade fina com o mesmo tipo de produto, cada um com um rótulo curto (seg, ter, qua…), e a última casa é a ideia. Campos: itens (3 ou 5: {foto, texto}), destaque (texto da última casa), titulo, chamada.",
    "no-meio": "CONCEITO. O herói É um sinal da frase: fica entre dois números ou sílabas gigantes (00 | 00, SÁ | BADO). Campos: esquerda, direita (1 a 3 letras cada), recorte, titulo, chamada, clima (noite ou claro).",
}
EXIGE = {
    "foto-na-palavra": (("linhas", 1), ("foto", 1), ("titulo", 1)),
    "tom-sobre-tom": (("palavra", 1), ("recorte", 1), ("cor_marca", 1), ("titulo", 1)),
    "duas-metades": (("esquerda", 1), ("direita", 1), ("recorte", 1), ("titulo", 1)),
    "encaixe": (("recorte", 1), ("destaque", 1), ("titulo", 1)),
    "ritmo": (("itens", 3), ("destaque", 1), ("titulo", 1)),
    "no-meio": (("esquerda", 1), ("direita", 1), ("recorte", 1), ("titulo", 1)),
}
CSS = """
.cg{font-family:Archivo;font-stretch:106%%;font-weight:780;line-height:.8;letter-spacing:-.055em}.cs{font-family:Bodoni,serif;font-weight:480;line-height:.86;letter-spacing:-.045em}
.ct{font:430 38px/1.16 Archivo;letter-spacing:-.018em}.cl{font:620 29px/1 Archivo;letter-spacing:-.005em;display:inline-block;padding-bottom:9px;border-bottom:2.5px solid;white-space:nowrap}
"""


def _x(v) -> str:
    return h.escape(str(v or "").strip())


def _quebra(v) -> str:
    return "<br>".join(h.escape(x) for x in str(v or "").strip().split("\n"))


def _preco(d: dict) -> str:
    v = re.sub(r"^\s*R\$\s*", "", str(d.get("preco") or "").strip())
    return ("R$ " if re.match(r"^[\d.,]+$", v) else "") + h.escape(v) if v else ""


def silhueta(arquivo: str, larg: float) -> tuple[str, int]:
    """O contorno do recorte como caminho SVG, na largura pedida."""
    import cv2
    import numpy as np
    from PIL import Image
    with Image.open(arquivo) as im:
        a = np.asarray(im.getchannel("A"))
    k = larg / a.shape[1]
    m = cv2.GaussianBlur(a, (0, 0), max(1.5, a.shape[1] / 260))
    cs, _ = cv2.findContours((m > 120).astype("uint8"), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    c = max(cs, key=cv2.contourArea)[:, 0, :].astype(float)
    n = max(3, len(c) // 420)
    # média móvel: traço de designer, não serrilha de pixel
    j = 2 * n + 1
    s = np.stack([np.convolve(np.r_[c[-j:, i], c[:, i], c[:j, i]], np.ones(j) / j, "same")[j:-j] for i in (0, 1)], 1)[::n] * k
    return "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in s) + "Z", round(a.shape[0] * k)


def _no_eixo(d: dict, pessoa, larg: int, eixo: int, y: int, ate: int) -> str:
    if d.get("_prop") and d.get("_base", True):
        larg = max(larg, round((ate - y) * d["_prop"]) + 4)
    return pessoa(larg, round(eixo - larg * float(d.get("_eixo") or .5)), y, ate)


def montar(modelo: str, d: dict, W: int, H: int, u, pessoa, tinta, mistura) -> str:
    c, p = d["cor_clara"], d["cor_marca"]
    tp, tc, S = tinta(p), tinta(c), H - 1350
    y0 = 64 if S <= 0 else 250                              # topo livre da interface
    b0 = 64 if S <= 0 else 240                              # base livre da interface
    letra = "cs" if str(d.get("fonte") or "") == "classica" else "cg"

    def marca(cor_do_fundo_clara: bool, st: str) -> str:
        src = u(d.get("simbolo_escuro") or d.get("logo_escura")) if cor_do_fundo_clara else u(d.get("simbolo_claro") or d.get("logo_clara"))
        return f'<img class="logo" src="{src}" style="position:absolute;height:64px;max-width:230px;object-fit:contain;{st}">' if src else ""

    def pe(cor: str, st: str = "") -> str:
        """Assinatura da peça: uma linha de apoio à esquerda, a ação à direita. Só isso."""
        pr = _preco(d)
        return (f'<div class="a" style="left:64px;right:64px;bottom:{b0}px;display:flex;justify-content:space-between;align-items:flex-end;gap:50px;color:{cor};{st}"><p class="ct" style="max-width:600px">{_quebra(d.get("titulo"))}</p>'
                f'<div style="text-align:right;flex:none">{f"<p class=ct style=margin-bottom:14px>{pr}</p>" if pr else ""}{f"<span class=cl>{_x(d.get("chamada"))}</span>" if d.get("chamada") else ""}</div></div>')

    if modelo == "foto-na-palavra":
        ls = [str(x) for x in (d["linhas"] if isinstance(d["linhas"], (list, tuple)) else [d["linhas"]])][:3]
        ft = d["foto"] if isinstance(d["foto"], dict) else {"foto": d["foto"]}
        topo, base = y0 + 110, H - b0 - 150
        alt = (base - topo) / len(ls)
        # a mesma foto atravessa todas as linhas: SVG com a palavra como máscara
        txt = "".join(f'<text class="{letra}" x="{W / 2}" y="{topo + alt * (i + 1) - alt * .035:.0f}" text-anchor="middle" font-size="{alt * 1.36:.0f}" textLength="{W - 104}" lengthAdjust="spacingAndGlyphs" style="line-height:1;letter-spacing:0">{h.escape(x)}</text>' for i, x in enumerate(ls))
        fx, fy = (re.findall(r"[\d.]+", str(ft.get("foco") or "50% 50%")) + ["50", "50"])[:2]
        z = max(100.0, float((re.findall(r"[\d.]+", str(ft.get("zoom") or "100")) or ["100"])[0]))
        iw, ih = (W - 104) * z / 100, (base - topo) * z / 100
        return (f'<div class="a" style="inset:0;background:{c}"></div>{marca(tc != "#FFFFFF", f"left:64px;top:{y0}px")}'
                f'<svg class="a" style="left:0;top:0" width="{W}" height="{H}"><defs><mask id="m"><g fill="#fff">{txt}</g></mask></defs>'
                f'<image href="{u(ft["foto"])}" x="{52 - (iw - (W - 104)) * float(fx) / 100:.0f}" y="{topo - (ih - (base - topo)) * float(fy) / 100:.0f}" width="{iw:.0f}" height="{ih:.0f}" preserveAspectRatio="xMidYMid slice" mask="url(#m)"/></svg>'
                + pe(tc))

    if modelo == "tom-sobre-tom":
        fundo = mistura(p, "#FFFFFF", .1)
        sombra, luz = mistura(p, "#000000", .26), mistura(p, "#FFFFFF", .34)
        cor = "#FFFFFF" if tinta(p) == "#FFFFFF" else mistura(p, "#000000", .8)
        return (f'<div class="a" style="inset:0;background:radial-gradient(62% 48% at 50% 46%,{luz},{fundo} 58%,{mistura(p, "#000000", .1)})"></div>{marca(cor != "#FFFFFF", f"left:50%;transform:translateX(-50%);top:{y0}px")}'
                f'<p class="a {letra}" data-larg="{W - 56}" data-crescer data-max="620" data-centro style="left:0;top:{y0 + 150}px;font-size:300px;white-space:nowrap;color:{mistura(p, sombra, .62)}">{_x(d["palavra"])}</p>'
                + pessoa(900 if S <= 0 else 1010, 90 if S <= 0 else 35, y0 + 250 + S // 9, H)
                + f'<div class="a" style="left:0;right:0;bottom:0;height:{b0 + 250}px;background:linear-gradient(180deg,transparent,{mistura(p, "#000000", .42)})"></div>' + pe("#FFFFFF"))

    if modelo == "duas-metades":
        m, rec = W // 2, u(d["recorte"])
        larg, x, y = 820 if S <= 0 else 960, 130 if S <= 0 else 60, y0 + 330 + S // 9
        if d.get("_prop"):
            larg = max(larg, round((H - y) * d["_prop"]) + 4)
        x = round(m - larg * float(d.get("_eixo") or .5))      # o rosto fica no eixo: é ele que as duas metades dividem
        larg, x, y = int(d.get("recorte_largura") or larg), x + int(d.get("recorte_x") or 0), y + int(d.get("recorte_y") or 0)
        noite = mistura(p, "#000000", .3)
        img = lambda extra: f'<img class="recorte" src="{rec}" style="width:{larg}px;left:{x}px;top:{y}px;{extra}">'  # noqa: E731
        palavra = lambda t, st, cor: f'<p class="a {letra}" data-larg="{m - 92}" data-crescer data-max="190" style="{st};top:{y0 + 150}px;font-size:120px;white-space:nowrap;color:{cor}">{_x(t)}</p>'  # noqa: E731
        return (f'<div class="a" style="left:0;top:0;width:{m}px;height:{H}px;background:linear-gradient(180deg,{mistura(c, "#FFFFFF", .5)},{c})"></div><div class="a" style="left:{m}px;top:0;width:{W - m}px;height:{H}px;background:radial-gradient(90% 50% at 40% 46%,{mistura(p, "#FFFFFF", .12)},{noite} 78%)"></div>'
                + marca(tc != "#FFFFFF", f"left:64px;top:{y0}px") + palavra(d["esquerda"], "left:56px", tc) + palavra(d["direita"], f"left:{m + 36}px", "#FFFFFF" if tinta(noite) == "#FFFFFF" else tc)
                + f'<div class="a" style="left:0;top:0;width:{m}px;height:{H}px;overflow:hidden">{img("filter:brightness(1.04) saturate(1.02)")}</div>'
                + f'<div class="a" style="left:{m}px;top:0;width:{W - m}px;height:{H}px;overflow:hidden">{img(f"left:{x - m}px;filter:brightness(.58) contrast(1.08) saturate(.88)")}'
                  f'<div class="a" style="inset:0;-webkit-mask:url({rec}) {x - m}px {y}px/{larg}px auto no-repeat;background:linear-gradient(90deg,transparent 30%,{mistura(p, "#FFFFFF", .3)});opacity:.34;mix-blend-mode:screen"></div></div>'
                + f'<div class="a" style="left:0;right:0;bottom:0;height:{b0 + 230}px;background:linear-gradient(180deg,transparent,rgba(12,10,12,.74))"></div>' + pe("#FFFFFF"))

    if modelo == "encaixe":
        larg = 640 if S <= 0 else 760
        prop = d.get("_prop") or .8
        if larg / prop > H - y0 - b0 - 500 - S // 5:
            larg = round((H - y0 - b0 - 500 - S // 5) * prop)
        caminho, alt = silhueta(d["recorte"], larg)
        x, y = W - larg - 74, y0 + 330 + S // 7
        return (f'<div class="a" style="inset:0;background:radial-gradient(70% 55% at 62% 56%,{mistura(c, "#FFFFFF", .72)},{c} 80%)"></div>{marca(tc != "#FFFFFF", f"right:64px;top:{y0}px")}'
                f'<p class="a {letra}" data-livre data-larg="{W - 330}" style="left:58px;top:{y0 - 4}px;font-size:{176 if S <= 0 else 200}px;line-height:.88;color:{p}">{_quebra(d["destaque"])}</p>'
                f'<svg class="a" style="left:{x - 6}px;top:{y - 6}px;overflow:visible" width="{larg + 12}" height="{alt + 12}"><path transform="translate(6 6)" d="{caminho}" fill="{mistura(c, p, .05)}" stroke="{p}" stroke-width="3.4" stroke-dasharray="3 13" stroke-linecap="round"/></svg>'
                f'<img class="recorte" src="{u(d["recorte"])}" style="width:{larg}px;left:{x - round(larg * .3) + int(d.get("recorte_x") or 0)}px;top:{y + round(larg * .1) + int(d.get("recorte_y") or 0)}px;transform:rotate(-7deg)">' + pe(tc))

    if modelo == "ritmo":
        it = [x for x in d["itens"] if isinstance(x, dict)][:5]
        it = it if len(it) == 5 else it[:3]
        col, lin = (3, 2) if len(it) == 5 else (2, 2)
        topo, base = y0 + 118, H - b0 - 150
        cw, ch = (W - 128) / col, (base - topo) / lin
        fio = mistura(c, tc, .2)
        casas = "".join(
            f'<div class="a" style="left:{64 + i % col * cw:.1f}px;top:{topo + i // col * ch:.1f}px;width:{cw:.1f}px;height:{ch:.1f}px;border:1.5px solid {fio};margin:-.75px"><img src="{u(x.get("foto"))}" style="position:absolute;left:9%;top:15%;width:82%;height:74%;object-fit:contain">'
            f'<p style="position:absolute;left:18px;top:16px;font:560 28px/1 Archivo;color:{tc}">{_x(x.get("texto"))}</p></div>' for i, x in enumerate(it))
        i = len(it)
        return (f'<div class="a" style="inset:0;background:{c}"></div>{marca(tc != "#FFFFFF", f"left:64px;top:{y0 - 6}px")}{casas}<div class="a" style="left:{64 + i % col * cw:.1f}px;top:{topo + i // col * ch:.1f}px;width:{cw:.1f}px;height:{ch:.1f}px;background:{p};color:{tp}">'
                f'<p class="{letra}" data-larg="{cw - 44:.0f}" style="position:absolute;left:22px;bottom:26px;font-size:{112 if col == 2 else 74}px;line-height:.9">{_quebra(d["destaque"])}</p></div>' + pe(tc))

    if modelo == "no-meio":
        noite = str(d.get("clima") or "noite") != "claro"
        fundo = f"radial-gradient(56% 40% at 50% 60%,{mistura(p, '#FFFFFF', .16)},{mistura(p, '#000000', .35)} 62%,{mistura(p, '#000000', .72)})" if noite else f"radial-gradient(60% 46% at 50% 56%,#FFFFFF,{c} 76%)"
        cor = (c if tc != "#FFFFFF" else "#FFFFFF") if noite else p
        y = y0 + 300 + S // 8
        lado = lambda t, st: f'<p class="a {letra}" data-larg="{440}" data-crescer data-max="{500 if S <= 0 else 560}" style="{st};top:{y0 + 170 + S // 10}px;font-size:300px;white-space:nowrap;color:{cor}">{_x(t)}</p>'  # noqa: E731
        return (f'<div class="a" style="inset:0;background:{fundo}"></div>{marca(not noite, f"left:50%;transform:translateX(-50%);top:{y0}px")}' + lado(d["esquerda"], "left:30px") + lado(d["direita"], f"left:{W - 470}px")
                + _no_eixo(d, pessoa, 640 if S <= 0 else 760, W // 2, y, H)
                + (f'<div class="a" style="left:0;right:0;bottom:0;height:{b0 + 240}px;background:linear-gradient(180deg,transparent,{mistura(p, "#000000", .74)})"></div>' if noite else f'<div class="a" style="left:0;right:0;bottom:0;height:{b0 + 200}px;background:linear-gradient(180deg,transparent,{c} 60%)"></div>')
                + pe("#FFFFFF" if noite else tc))
    raise ValueError(f"conceito desconhecido: {modelo}")

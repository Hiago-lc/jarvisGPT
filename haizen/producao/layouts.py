"""Layouts prontos de varejo, no nível de portfólio de social media: o agente escolhe um e troca foto, texto e cor.

A composição (grade, hierarquia, camadas, etiquetas, fita da marca, detalhes) já está resolvida e testada aqui;
o que decide a qualidade passa a ser a FOTO e o TEXTO. Depois de desenhar, o código confere se a pessoa ou o
produto não tapou nenhum texto e afasta a foto sozinho.
"""
from __future__ import annotations

import html as h
import json
import re
from pathlib import Path

FONTES = Path(__file__).resolve().parent / "kit" / "fontes"
from haizen.producao import conceitos

FORMATOS = {"feed": (1080, 1350), "stories": (1080, 1920), "quadrado": (1080, 1080)}
MODELOS = {
    **conceitos.MODELOS,
    "catalogo-classico": "Editorial de catálogo, fundo branco: tira com 3 fotos em cima (gente usando ou closes), título fino e elegante e o PRODUTO recortado grande embaixo, encostando no título. Campos: fotos (3), destaque, texto, recorte (produto), preco, condicao, chamada.",
    "foto-na-foto": "Close do tecido ocupando tudo e, no centro, uma foto inteira com moldura branca; etiquetas brancas nas laterais. Campos: fundo {foto,foco,zoom} (close da mesma peça), foto, etiqueta_esq, etiqueta_dir, chamada.",
    "mosaico": "4 quadros sem espaço entre eles: o primeiro é o close do tecido com cartela de cor, nome e preço; os outros 3 são a peça em uso. Campos: fotos (4, a 1ª é o close), cor_nome, titulo, preco, condicao.",
    "frente-e-costas": "Lançamento: fundo cinza-claro limpo, título em duas espessuras e duas pessoas recortadas (uma na frente, outra atrás; ou frente e costas). Campos: titulo, destaque, texto, recorte (frente), recorte2 (atrás), preco, condicao.",
    "kit-duplo": "Oferta de kit com 2 produtos recortados GRANDES e sobrepostos (nunca em caixa), título em serifa e preço forte. Campos: titulo, destaque, recorte (frente), recorte2 (atrás), preco, condicao, chamada.",
    "grade-detalhes": "Qualidade: 9 closes da mesma peça colados (gola, botão, punho, bordado, barra), frase curta embaixo. Campos: fotos (de 3 a 9, com foco/zoom), titulo, texto.",
    "oferta-dividida": "Preço forte. Coluna clara com produto, preço e cupom; painel na cor da marca com a pessoa/produto (recorte) cruzando os dois; fita da marca. Campos: titulo, destaque, preco, de, condicao, cupom, detalhe_foto.",
    "palavra-gigante": "Campanha/tema. Uma palavra enorme atrás da pessoa (recorte), detalhes do tecido em círculos com legenda, barra com chamada. Campos: palavra, titulo, chamada, detalhes[{foto,texto}] (até 3).",
    "produto-detalhes": "Mostrar qualidade. Pessoa/produto grande no centro, coluna de detalhes com texto, cartela de cores, título empilhado. Campos: sobre, titulo, destaque, detalhes (3 ou 4), cores[#hex], preco.",
    "faixas": "Marca/coleção. 4 faixas arredondadas em preto e branco com fotos de ambiente e a pessoa colorida na frente. Campos: fotos (4), titulo, destaque.",
    "cupom-sobre-foto": "Foto inteira (campo foto) e um cartão de cupom picotado por cima com frase curta e oferta; painel lateral na cor da marca. Campos: foto, titulo, texto, oferta, vertical.",
    "colagem": "Lançamento ou kit. Três fotos em molduras de tamanhos diferentes, título forte, preço em etiqueta. Campos: fotos (3), sobre, titulo, destaque, preco, condicao.",
}


def _lum(c: str) -> float:
    c = c.lstrip("#")
    r, g, b = (int(c[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return .2126 * r ** 2.2 + .7152 * g ** 2.2 + .0722 * b ** 2.2


def _tinta(fundo: str) -> str:
    return "#17130F" if _lum(fundo) > .3 else "#FFFFFF"


def _mistura(a: str, b: str, t: float) -> str:
    x, y = ([int(c.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)] for c in (a, b))
    return "#" + "".join(f"{round(p + (q - p) * t):02X}" for p, q in zip(x, y))


def _e(d: dict, k: str) -> str:
    return h.escape(str(d.get(k) or "").strip())


def _url(p) -> str:
    return Path(str(p)).resolve().as_uri() if p else ""


def _preco(d: dict, tam: int, cor: str = "inherit", larg: int = 0) -> str:
    m = re.search(r"(\d[\d.]*)(?:,(\d{2}))?", str(d.get("preco") or ""))
    if not m:
        return ""
    cent = m[2] if m[2] and m[2] != "00" else ""
    return (f'<div class="preco"' + (f' data-larg="{larg}"' if larg else "") + f' style="white-space:nowrap;font-size:{tam}px;color:{cor}"><i>R$</i><b data-livre>{m[1]}</b>' + (f"<u>,{cent}</u>" if cent else "") + "</div>")


def _de(d: dict) -> str:
    m = re.search(r"\d[\d.]*(?:,\d{2})?", str(d.get("de") or ""))
    return f'<div class="de">de <s>R$ {m[0]}</s></div>' if m else ""


def _fita(d: dict, topo: int, giro: float, fundo: str, tinta: str) -> str:
    t = _e(d, "fita") or _e(d, "marca")
    if not t:
        return ""
    un = f"<b>{t.upper()}</b><span>✦</span>"
    return f'<div class="fita" style="top:{topo}px;transform:rotate({giro}deg);background:{fundo};color:{tinta}"><div>{un * 14}</div></div>'


def _bolha(x: dict, tam: int) -> str:
    return (f'<div class="bolha"><div style="width:{tam}px;height:{tam}px;background-image:url({_url(x.get("foto"))});background-position:{h.escape(str(x.get("foco") or "50% 50%"))};'
            f'background-size:{h.escape(str(x.get("zoom") or "cover"))}"></div><p data-livre>{h.escape(str(x.get("texto") or ""))}</p></div>')


_CSS = """
@font-face{font-family:Outfit;src:url(%(o)s);font-weight:100 900}
@font-face{font-family:Archivo;src:url(%(a)s);font-weight:100 900;font-stretch:62%% 125%%}
@font-face{font-family:Italiana;src:url(%(i)s)}@font-face{font-family:Bodoni;src:url(%(b)s);font-weight:400 900}@font-face{font-family:Bodoni;font-style:italic;src:url(%(bi)s);font-weight:400 900}
*{margin:0;padding:0;box-sizing:border-box}html,body{width:%(W)dpx;height:%(H)dpx;overflow:hidden}
body{position:relative;font-family:Outfit,Arial;-webkit-font-smoothing:antialiased;color:var(--t)}
.a{position:absolute}.logo{position:absolute;object-fit:contain;object-position:left center}
.recorte{position:absolute;display:block}.com-sombra .sombra{filter:drop-shadow(0 26px 34px rgba(20,12,8,.28))}
.preco{display:flex;align-items:flex-start;line-height:.76;font-family:Archivo;font-weight:750;letter-spacing:-.055em}.preco i{font:600 .19em/1 Outfit;letter-spacing:0;margin:.06em .12em 0 0}.preco u{text-decoration:none;font-size:.3em;letter-spacing:-.02em;line-height:.8}
.de{font-size:32px;font-weight:400;opacity:.75}.de s{text-decoration-thickness:3px;text-decoration-color:#D5303E}
.fita{position:absolute;left:-60px;width:1240px;height:58px;overflow:hidden;box-shadow:0 10px 24px rgba(0,0,0,.22)}.fita div{display:flex;align-items:center;gap:26px;height:58px;white-space:nowrap;font:700 25px Archivo;letter-spacing:.08em}.fita span{font-size:20px}
.cupom{position:relative;display:inline-block;padding:20px 32px;font-weight:600;font-size:31px;line-height:1.15;border-radius:14px;-webkit-mask:radial-gradient(circle 12px at 0 50%%,#0000 98%%,#000) left/51%% 100%% no-repeat,radial-gradient(circle 12px at 100%% 50%%,#0000 98%%,#000) right/51%% 100%% no-repeat}
.bolha{display:flex;align-items:center;gap:20px}.bolha div{flex:none;border-radius:50%%;background-size:cover;border:6px solid var(--c);box-shadow:0 0 0 2px var(--p),0 14px 26px rgba(20,12,8,.18)}.bolha p{font-size:27px;font-weight:500;line-height:1.12}
.sobre{font:700 26px Archivo;letter-spacing:.14em;text-transform:uppercase}
.gde{font-family:Archivo;font-weight:850;font-stretch:88%%;letter-spacing:-.035em;line-height:.86;text-transform:uppercase}
.luz{position:absolute;inset:0;background:radial-gradient(75%% 55%% at 62%% 38%%,rgba(255,255,255,.55),transparent 70%%),linear-gradient(180deg,transparent 60%%,rgba(40,24,14,.16))}
.ital{font-family:Italiana,Bodoni,serif;font-weight:400;line-height:.95;text-transform:uppercase;letter-spacing:-.01em}.bod{font-family:Bodoni,serif;font-weight:500;line-height:1;letter-spacing:-.02em}.larga{font-family:Archivo;font-stretch:125%%;letter-spacing:-.01em;line-height:1}
.pil{display:inline-block;padding:22px 38px;border-radius:60px;font:650 28px/1 Archivo;font-stretch:108%%;letter-spacing:.02em;white-space:nowrap}.etq{position:absolute;background:#fff;color:#17130F;padding:12px 20px;font:700 26px/1.1 Archivo;font-stretch:118%%;letter-spacing:.03em}
.vert{position:absolute;writing-mode:vertical-rl;font:600 25px Archivo;letter-spacing:.2em;text-transform:uppercase}
"""


def _fundo(x) -> str:
    x = x if isinstance(x, dict) else {"foto": x}
    return f'background:url({_url(x.get("foto"))}) {h.escape(str(x.get("foco") or "center"))}/{h.escape(str(x.get("zoom") or "cover"))} no-repeat'


def _segundo(d: dict, larg: int, x: int, y: int, ate: int = 0, giro: int = 0) -> str:
    """O segundo recorte, atrás do principal."""
    if not d.get("recorte2"):
        return ""
    y += int(d.get("recorte2_y") or 0)
    if ate and d.get("_prop2"):
        larg = max(larg, round((ate - y) * d["_prop2"]) + 4)
    return f'<img class="recorte sombra" src="{_url(d["recorte2"])}" style="width:{larg}px;left:{x + int(d.get("recorte2_x") or 0)}px;top:{y}px;transform:rotate({giro}deg)">'


def _html(modelo: str, d: dict, W: int, H: int, dx: int = 0) -> str:
    c, p = d["cor_clara"], d["cor_marca"]
    tp, tc = _tinta(p), _tinta(c)
    esc = _mistura(p, "#000000", .45)
    S = H - 1350                                      # o que sobra nos stories
    y0 = 40 if S <= 0 else 230                        # zona segura do topo
    logo_c, logo_p = (_url(d.get("logo_escura")) if tc != "#FFFFFF" else _url(d.get("logo_clara"))), (_url(d.get("logo_clara")) if tp == "#FFFFFF" else _url(d.get("logo_escura")))
    rec = _url(d.get("recorte"))
    lr, xr, yr = int(d.get("recorte_largura") or 0), int(d.get("recorte_x") or 0) + dx, int(d.get("recorte_y") or 0)

    def logo(u, st):
        return f'<img class="logo" src="{u}" style="{st}">' if u else ""

    def pessoa(larg, x, y, classe="sombra", ate=0):
        if ate and d.get("_prop") and d.get("_base", True):                    # corpo cortado: tem que chegar até a borda (ou até a barra)
            larg = max(larg, round((ate - y) * d["_prop"]) + 4)
        return f'<img id="recorte" class="recorte {classe}" src="{rec}" style="width:{lr or larg}px;left:{x + xr}px;top:{y + yr}px">' if rec else ""
    base = f"body{{--c:{c};--p:{p};--t:{tc};background:{c}}}"
    if modelo in conceitos.MODELOS:
        corpo = conceitos.montar(modelo, d, W, H, _url, lambda larg, x, y, ate: pessoa(larg, x, y, ate=ate), _tinta, _mistura)
    elif modelo == "oferta-dividida":
        k = 500
        marca = _url(d.get("simbolo_claro")) if tp == "#FFFFFF" else _url(d.get("simbolo_escuro"))
        det = _url(d.get("detalhe_foto"))
        corpo = (
            f'<div class="a" style="left:{k}px;top:0;width:{W - k}px;height:{H}px;overflow:hidden;background:radial-gradient(90% 60% at 45% 34%,{_mistura(p, "#FFFFFF", .16)},{p} 60%,{esc})">'
            + (f'<img class="a" src="{marca}" style="width:900px;left:-60px;top:{-110 + S // 3}px;opacity:.12">' if marca else "") + "</div>"
            + (f'<div class="vert" style="right:34px;top:{y0 + 34}px;color:{tp}">{_e(d, "vertical")}</div>' if d.get("vertical") else "")
            + logo(logo_c, f"left:60px;top:{y0 + 20}px;width:250px;height:108px")
            + f'<div class="a" style="left:60px;top:{y0 + 214 + S // 6}px;width:420px"><p data-livre style="font-size:46px;font-weight:350;line-height:1.04">{_e(d, "titulo")}</p>'
              f'<p data-livre class="gde" data-larg="440" style="font-size:112px;margin-top:10px;color:{p}">{_e(d, "destaque")}</p></div>'
            + f'<div class="a" style="left:60px;top:{y0 + 520 + S // 5}px">{_de(d)}<div style="height:16px"></div>{_preco(d, 226, larg=k - 84)}'
              f'<p data-livre style="font-size:32px;font-weight:500;margin-top:30px">{_e(d, "condicao")}</p></div>'
            + pessoa(960, 400, 140 + S // 2, ate=H)
            + (f'<div class="a" style="left:60px;top:{y0 + 900 + S // 3}px;width:190px;height:190px;border-radius:26px;background:url({det}) center/cover;border:7px solid #fff;box-shadow:0 16px 30px rgba(20,12,8,.2);transform:rotate(-4deg)"></div>' if det else "")
            + _fita(d, H - 196, -3.2, "#17130F", "#FFFFFF")
            + (f'<div class="a" style="left:60px;bottom:{34 if S <= 0 else 300}px"><span class="cupom" style="background:{p};color:{tp}">{_e(d, "cupom")}</span></div>' if d.get("cupom") else ""))
    elif modelo == "palavra-gigante":
        dts = (d.get("detalhes") or [])[:3]
        corpo = (
            f'<div class="a" style="inset:0;background:{_mistura(c, p, .06)}"></div><div class="luz"></div>'
            + logo(logo_c, f"left:60px;top:{y0 + 8}px;width:220px;height:96px")
            + f'<p class="a sobre" style="right:60px;top:{y0 + 42}px">{_e(d, "titulo")}</p>'
            + f'<p class="a gde" data-larg="980" data-crescer style="left:50px;top:{y0 + 128}px;font-size:360px;color:{p};white-space:nowrap">{_e(d, "palavra")}</p>'
            + f'<p class="a gde" data-larg="980" data-crescer style="left:50px;top:{y0 + 420}px;font-size:360px;color:transparent;-webkit-text-stroke:3px {_mistura(p, c, .45)};white-space:nowrap" aria-hidden="true">{_e(d, "palavra")}</p>'
            + pessoa(900, 270, 330 + S // 2, ate=H - (170 if S <= 0 else 400))
            + f'<div class="a" style="left:60px;top:{H - (206 if S <= 0 else 436) - 40 - 162 * max(1, len(dts))}px;width:330px;display:grid;gap:22px">{"".join(_bolha(x, 128) for x in dts)}</div>'
            + f'<div class="a" style="left:0;bottom:0;width:{W}px;height:{170 if S <= 0 else 400}px;background:{p}"></div>'
            + _fita(d, H - (206 if S <= 0 else 436), 0, "#17130F", "#FFFFFF")
            + f'<div class="a" style="left:60px;bottom:{38 if S <= 0 else 262}px;right:60px;display:flex;justify-content:space-between;align-items:center;color:{tp}"><p data-livre style="font-size:46px;font-weight:350;line-height:1.02;max-width:600px">{_e(d, "chamada")}</p>'
            + (f'<span class="cupom" style="background:{c};color:{tc}">{_e(d, "cupom")}</span>' if d.get("cupom") else "") + "</div>")
    elif modelo == "produto-detalhes":
        dts = (d.get("detalhes") or [])[:4]
        cores = "".join(f'<i style="width:46px;height:46px;border-radius:12px;background:{h.escape(str(x))};border:2px solid rgba(0,0,0,.14)"></i>' for x in (d.get("cores") or [])[:6])
        corpo = (
            f'<div class="a" style="inset:0;background:linear-gradient(160deg,{_mistura(c, "#FFFFFF", .5)},{c} 55%,{_mistura(c, "#6B5642", .22)})"></div>'
            + f'<p class="a gde" style="left:-14px;top:{H - 190}px;writing-mode:vertical-rl;transform-origin:0 0;font-size:300px;transform:translateY(-100%);color:{p};opacity:.09;white-space:nowrap" aria-hidden="true">{_e(d, "destaque")}</p>'
            + pessoa(800, -10, 372 + S // 2, ate=H - (0 if not d.get("preco") else 180 if S <= 0 else 430))
            + f'<div class="a" style="left:60px;top:{y0 + 20}px;width:660px"><p class="sobre" data-livre>{_e(d, "sobre")}</p><p data-livre style="font-size:62px;font-weight:350;line-height:1;margin-top:16px">{_e(d, "titulo")}</p>'
              f'<p data-livre class="gde" data-larg="640" style="font-size:150px;color:{p};margin-top:6px">{_e(d, "destaque")}</p><div style="display:flex;gap:12px;margin-top:24px">{cores}</div></div>'
            + logo(logo_c, f"right:56px;top:{y0 + 14}px;width:200px;height:90px;object-position:right center")
            + f'<div class="a" style="right:44px;top:{y0 + 250 + S // 2}px;width:250px;display:grid;gap:26px">'
            + "".join(f'<div style="text-align:center"><div style="width:150px;height:150px;margin:0 auto;border-radius:50%;background:url({_url(x.get("foto"))}) {h.escape(str(x.get("foco") or "center"))}/{h.escape(str(x.get("zoom") or "cover"))};border:6px solid {c};box-shadow:0 0 0 2px {p},0 14px 26px rgba(20,12,8,.18)"></div><p data-livre style="font-size:26px;font-weight:500;line-height:1.1;margin-top:14px">{h.escape(str(x.get("texto") or ""))}</p></div>' for x in dts) + "</div>"
            + (f'<div class="a" style="left:0;bottom:0;background:{p};color:{tp};padding:34px 46px {36 if S <= 0 else 290}px 60px;border-radius:0 34px 0 0"><div style="display:flex;align-items:flex-end;gap:34px">{_preco(d, 150)}<p style="font-size:30px;font-weight:450;line-height:1.12;max-width:330px">{_e(d, "condicao")}</p></div></div>' if d.get("preco") else ""))
    elif modelo == "faixas":
        fs = (list(d.get("fotos") or []) * 4)[:4]
        alt = (H - y0 - (190 if S <= 0 else 420) - 3 * 18) // 4
        corpo = "".join(
            f'<div class="a" style="left:44px;top:{y0 + i * (alt + 18)}px;width:{W - 88}px;height:{alt}px;border-radius:46px;overflow:hidden;background:#1c1a19"><div style="position:absolute;inset:0;background:url({_url(x["foto"] if isinstance(x, dict) else x)}) {h.escape(str(x.get("foco") if isinstance(x, dict) and x.get("foco") else "center"))}/{h.escape(str(x.get("zoom") if isinstance(x, dict) and x.get("zoom") else "cover"))} no-repeat;filter:grayscale(1) contrast(1.12) brightness(.62)"></div></div>'
            for i, x in enumerate(fs)) + pessoa(820, 130, y0 + 90 + S // 3) + (
            f'<div class="a" style="left:0;bottom:0;width:{W}px;height:{172 if S <= 0 else 402}px;background:{c}"></div>'
            + logo(logo_c, f"left:52px;bottom:{36 if S <= 0 else 270}px;width:240px;height:104px")
            + f'<p class="a" style="right:56px;bottom:{52 if S <= 0 else 286}px;text-align:right;font-size:44px;font-weight:350;line-height:1.02">{_e(d, "titulo")}<br><b class="gde" style="font-size:54px;color:{p}">{_e(d, "destaque")}</b></p>')
    elif modelo == "cupom-sobre-foto":
        corpo = (
            f'<div class="a" style="inset:0;background:url({_url(d.get("foto"))}) {h.escape(str(d.get("foco") or "center"))}/{h.escape(str(d.get("zoom") or "cover"))} no-repeat"></div>'
            f'<div class="a" style="right:0;top:0;width:330px;height:{H}px;background:{p}"></div><div class="a" style="inset:0;background:linear-gradient(180deg,rgba(0,0,0,.25),transparent 24%,transparent 70%,rgba(0,0,0,.4))"></div>'
            + logo(logo_p, f"right:56px;top:{y0 + 20}px;width:220px;height:96px;object-position:right center")
            + (f'<div class="vert" style="right:40px;bottom:{190 if S <= 0 else 440}px;color:{tp}">{_e(d, "vertical")}</div>' if d.get("vertical") else "")
            + f'<div class="a" style="right:110px;top:{y0 + 560 + S // 2}px;width:540px;padding:54px 50px 74px;text-align:center;background:#17130F;color:#fff;-webkit-mask:conic-gradient(from -45deg at bottom,#0000,#000 1deg 89deg,#0000 90deg) bottom/34px 51% repeat-x,linear-gradient(#000 0 0) top/100% 51% no-repeat">'
              f'<div style="height:2px;background:rgba(255,255,255,.35);margin-bottom:38px"></div><p style="font-size:54px;font-weight:350;line-height:1.06">{_e(d, "titulo")}</p><p style="font-size:33px;font-weight:400;line-height:1.2;margin-top:24px;opacity:.86">{_e(d, "texto")}</p>'
              f'<p class="gde" data-larg="440" data-crescer style="font-size:92px;margin-top:34px;white-space:nowrap">{_e(d, "oferta")}</p></div>'
            + _fita(d, H - (150 if S <= 0 else 380), 2.4, c, tc))
    elif modelo == "colagem":
        fs = (list(d.get("fotos") or []) * 3)[:3]

        def q(i, st):
            x = fs[i] if isinstance(fs[i], dict) else {"foto": fs[i]}
            return f'<div class="a" style="{st};background:url({_url(x["foto"])}) {h.escape(str(x.get("foco") or "center"))}/{h.escape(str(x.get("zoom") or "cover"))} no-repeat;box-shadow:0 22px 44px rgba(20,12,8,.2)"></div>'
        corpo = (
            f'<div class="a" style="left:0;top:0;width:{W}px;height:{H}px;background:{c}"></div><div class="a" style="right:0;top:0;width:400px;height:{560 + S // 2}px;background:{p}"></div>'
            + (q(0, f"left:60px;top:{y0 + 330 + S // 4}px;width:590px;height:{H - (y0 + 330 + S // 4) - (60 if S <= 0 else 300)}px") + q(1, f"right:60px;top:{y0 + 40}px;width:440px;height:{470 + S // 5}px") + q(2, f"right:60px;top:{y0 + 540 + S // 4}px;width:340px;height:{330 + S // 6}px") if fs else "")
            + pessoa(760, 330, 300 + S // 2)
            + logo(logo_c, f"left:60px;top:{y0 + 12}px;width:230px;height:100px")
            + f'<div class="a" style="left:60px;top:{y0 + 150}px;width:480px"><p class="sobre" style="color:{p}">{_e(d, "sobre")}</p><p data-livre class="gde" data-larg="500" style="font-size:104px;margin-top:12px">{_e(d, "destaque")}</p></div>'
            + f'<div class="a" style="right:0;bottom:{60 if S <= 0 else 300}px;background:{p};color:{tp};padding:34px 60px 34px 44px;border-radius:30px 0 0 30px;box-shadow:0 20px 40px rgba(20,12,8,.28)"><p style="font-size:34px;font-weight:450;margin-bottom:20px">{_e(d, "titulo")}</p>{_preco(d, 168)}<p style="font-size:28px;font-weight:450;margin-top:22px">{_e(d, "condicao")}</p></div>'
            + (f'<div class="vert" style="left:60px;bottom:{74 if S <= 0 else 310}px;writing-mode:horizontal-tb">{_e(d, "vertical")}</div>' if d.get("vertical") else ""))
    elif modelo == "catalogo-classico":
        fs = (list(d.get("fotos") or []) * 3)[:3]
        k = 1 if S <= 0 else 1.22
        ys, hs = y0 + 96, round(276 * k * (1 if S <= 0 else 1.12))
        yt = ys + hs + (26 if S <= 0 else 60)
        yp = yt + round(118 * k)
        base_ = H - (54 if S <= 0 else 300)
        larg = round(min((base_ - yp) * (d.get("_prop") or .77), 640 * k))
        corpo = (
            logo(logo_c, f"left:{W // 2 - 110}px;top:{y0}px;width:220px;height:76px;object-position:center")
            + "".join(f'<div class="a" style="left:{36 + i * 340}px;top:{ys}px;width:328px;height:{hs}px;{_fundo(x)}"></div>' for i, x in enumerate(fs))
            + f'<p class="a ital" data-larg="{880}" data-crescer data-max="{round(168 * k)}" data-centro style="left:0;top:{yt}px;font-size:150px;white-space:nowrap">{_e(d, "destaque")}</p>'
            + pessoa(larg, (W - larg) // 2, yp)
            + f'<p class="a" data-livre style="left:44px;top:{yp + round(70 * k)}px;width:{(W - larg) // 2 - 70 + round(larg * .12)}px;font-size:27px;font-weight:450;line-height:1.2">{_e(d, "texto")}</p>'
            + f'<div class="a" style="left:44px;top:{base_}px;transform:translateY(-100%)">{_de(d)}<div style="height:10px"></div>{_preco(d, 92, p)}<p data-livre style="font-size:25px;font-weight:500;line-height:1.15;margin-top:16px;max-width:{(W - larg) // 2 - 20}px">{_e(d, "condicao")}</p></div>'
            + (f'<p class="a" data-livre style="right:44px;top:{base_}px;transform:translateY(-100%);width:{(W - larg) // 2 - 64}px;text-align:right;font:650 27px/1.15 Archivo;color:{p};border-top:2px solid {p};padding-top:14px">{_e(d, "chamada")}</p>' if d.get("chamada") else ""))
    elif modelo == "foto-na-foto":
        fu = d.get("fundo") or d.get("foto")
        wf = 640 if S <= 0 else 690
        hf = 850 if S <= 0 else 1090
        yf = (H - hf) // 2 + (34 if S <= 0 else 0)
        xf = (W - wf) // 2
        corpo = (
            f'<div class="a" style="inset:0;{_fundo(fu)}"></div><div class="a" style="inset:0;background:linear-gradient(180deg,rgba(20,12,8,.42),rgba(20,12,8,.1) 30%,rgba(20,12,8,.1) 75%,rgba(20,12,8,.34))"></div>'
            + logo(_url(d.get("logo_clara")), f"left:{W // 2 - 150}px;top:{yf - 142}px;width:300px;height:104px;object-position:center")
            + f'<div class="a" style="left:{xf}px;top:{yf}px;width:{wf}px;height:{hf}px;border:9px solid #fff;{_fundo({"foto": d.get("foto"), "foco": d.get("foco"), "zoom": d.get("zoom")})}"></div>'
            + (f'<p class="etq" data-livre style="left:40px;top:{yf + hf // 2}px">{_e(d, "etiqueta_esq")}</p>' if d.get("etiqueta_esq") else "")
            + (f'<p class="etq" data-livre style="right:40px;top:{yf + hf // 2}px">{_e(d, "etiqueta_dir")}</p>' if d.get("etiqueta_dir") else "")
            + (f'<p class="etq" data-livre style="left:50%;top:{yf + hf + 34}px;transform:translateX(-50%);white-space:nowrap;font-size:32px;padding:16px 28px">{_e(d, "chamada")} →</p>' if d.get("chamada") else ""))
    elif modelo == "mosaico":
        fs = (list(d.get("fotos") or []) * 4)[:4]
        w2, h2 = W // 2, H // 2
        topo = 60 if S <= 0 else 250
        corpo = "".join(f'<div class="a" style="left:{i % 2 * w2}px;top:{i // 2 * h2}px;width:{w2}px;height:{h2}px;{_fundo(x)}"></div>' for i, x in enumerate(fs)) + (
            f'<div class="a" style="left:0;top:0;width:{w2}px;height:{h2}px;background:linear-gradient(180deg,rgba(15,10,8,.08) 40%,rgba(15,10,8,.62))"></div>'
            f'<div class="a" style="left:44px;top:{topo}px;width:230px;border:9px solid #fff;background:#fff"><div style="height:{170 if S <= 0 else 220}px;{_fundo({**(fs[0] if isinstance(fs[0], dict) else {"foto": fs[0]}), "zoom": "900%"})}"></div>'
            f'<div style="padding:14px 8px 10px;color:#17130F"><img src="{_url(d.get("logo_escura"))}" style="height:44px;max-width:196px;object-fit:contain;object-position:left;display:block"><p style="font-size:24px;font-weight:500;margin-top:10px;line-height:1.1">{_e(d, "cor_nome")}</p></div></div>'
            f'<div class="a" style="left:44px;top:{h2 - 40}px;transform:translateY(-100%);width:{w2 - 80}px;color:#fff"><p class="larga" data-larg="{w2 - 90}" style="font-size:52px;font-weight:750;text-transform:uppercase">{_e(d, "titulo")}</p>'
            + (f'<p style="display:inline-block;background:{p};color:{tp};font:750 44px/1 Archivo;font-stretch:112%;padding:12px 18px;margin-top:16px">R$ {_e(d, "preco").replace("R$", "").strip()}</p>' if d.get("preco") else "")
            + (f'<p style="font-size:26px;font-weight:500;margin-top:12px">{_e(d, "condicao")}</p>' if d.get("condicao") else "") + "</div>")
    elif modelo == "frente-e-costas":
        yt = y0 + 124
        corpo = (
            f'<div class="a" style="inset:0;background:radial-gradient(70% 50% at 50% 46%,#FFFFFF,{c} 78%)"></div>'
            + logo(logo_c, f"left:{W // 2 - 120}px;top:{y0 + 6}px;width:240px;height:84px;object-position:center")
            + f'<p class="a larga" data-larg="960" data-crescer data-max="104" data-centro style="left:0;top:{yt}px;font-size:90px;text-transform:uppercase;white-space:nowrap;font-weight:350">{_e(d, "titulo")} <b style="font-weight:850">{_e(d, "destaque")}</b></p>'
            + f'<p class="a larga" style="left:0;width:{W}px;top:{yt + 112}px;text-align:center;font-size:32px;font-weight:600;text-transform:uppercase;letter-spacing:.02em">{_e(d, "texto")}</p>'
            + _segundo(d, 640, 420, yt + 190 + S // 3, H)
            + pessoa(760, 10, yt + 270 + S // 3, ate=H)
            + (f'<div class="a" style="right:0;bottom:{70 if S <= 0 else 300}px;background:{p};color:{tp};padding:28px 44px 28px 34px">{_preco(d, 112)}<p style="font-size:26px;font-weight:500;margin-top:16px;max-width:320px;line-height:1.1">{_e(d, "condicao")}</p></div>' if d.get("preco") else ""))
    elif modelo == "kit-duplo":
        yt = y0 + 116
        rod = 250 if S <= 0 else 500
        lg = 660 if S <= 0 else 760
        corpo = (
            f'<div class="a" style="inset:0;background:radial-gradient(80% 60% at 50% 48%,{_mistura(c, "#FFFFFF", .6)},{c})"></div>'
            + logo(logo_c, f"left:{W // 2 - 120}px;top:{y0}px;width:240px;height:84px;object-position:center")
            + f'<p class="a bod" data-larg="960" data-crescer data-max="132" data-centro style="left:0;top:{yt}px;font-size:120px;white-space:nowrap">{_e(d, "titulo")} <i style="color:{p}">{_e(d, "destaque")}</i></p>'
            + _segundo(d, lg, W - lg + 30, yt + 158 + S // 6, 0, 7)
            + (pessoa(lg, -30, yt + 206 + S // 6).replace('style="', 'style="transform:rotate(-6deg);', 1))
            + f'<div class="a" style="left:0;bottom:0;width:{W}px;height:{rod}px;background:{p};color:{tp}"></div>'
            + f'<div class="a" style="left:56px;right:56px;bottom:{rod - 250}px;height:250px;display:flex;align-items:center;justify-content:space-between;color:{tp}"><div>{_de(d)}<div style="height:8px"></div>{_preco(d, 178)}</div><div style="text-align:right;max-width:460px"><p style="font-size:34px;font-weight:500;line-height:1.15">{_e(d, "condicao")}</p>'
            + (f'<span class="pil" style="background:{c};color:{tc};margin-top:24px">{_e(d, "chamada")}</span>' if d.get("chamada") else "") + "</div></div>")
    elif modelo == "grade-detalhes":
        fs = (list(d.get("fotos") or []) * 9)[:9]
        rod = 250 if S <= 0 else 520
        hq = (H - rod) // 3 + 1
        corpo = "".join(f'<div class="a" style="left:{i % 3 * 361}px;top:{i // 3 * (hq + 1)}px;width:359px;height:{hq - 1}px;{_fundo(x)}"></div>' for i, x in enumerate(fs)) + (
            f'<div class="a" style="left:0;bottom:0;width:{W}px;height:{rod - 4}px;background:{c}"></div>'
            + f'<div class="a" style="left:56px;top:{H - rod + 50}px;width:640px"><p class="bod" data-livre data-larg="620" style="font-size:76px;color:{p}">{_e(d, "titulo")}</p><p data-livre style="font-size:29px;font-weight:450;margin-top:16px;line-height:1.2">{_e(d, "texto")}</p></div>'
            + logo(logo_c, f"right:56px;top:{H - rod + 74}px;width:250px;height:104px;object-position:right center"))
    else:
        raise ValueError(f"modelo desconhecido: {modelo}. Use um destes: {', '.join(MODELOS)}")
    css = (_CSS + conceitos.CSS) % {"o": (FONTES / "outfit.woff2").as_uri(), "a": (FONTES / "archivo.woff2").as_uri(), "i": (FONTES / "italiana.woff2").as_uri(), "b": (FONTES / "bodoni.woff2").as_uri(), "bi": (FONTES / "bodoni-italico.woff2").as_uri(), "W": W, "H": H}
    return f'<!doctype html><html lang="pt-BR"><meta charset="utf-8"><style>{css}{base}</style><body{' class="com-sombra"' if d.get('sombra') else ''}>{corpo}</body></html>'


# Ajusta o tamanho do texto marcado para caber na largura (ou crescer até ela).
_AJUSTE = """async () => { for (const e of document.querySelectorAll('div')) { const z = (e.style.backgroundSize || '').match(/^([\\d.]+)%( auto)?$/), m = getComputedStyle(e).backgroundImage.match(/^url\\("(.*)"\\)$/); if (!z || !m) continue;
    const i = new Image(); i.src = m[1]; await i.decode().catch(() => {}); if (!i.naturalWidth) continue;      // zoom é sobre a foto já cobrindo o quadro: 100% = cobre, 300% = close
    e.style.backgroundSize = Math.max(e.clientWidth / i.naturalWidth, e.clientHeight / i.naturalHeight) * i.naturalWidth * Math.max(1, z[1] / 100) + 'px auto'; }
  for (const e of document.querySelectorAll('[data-larg]')) { const L = +e.dataset.larg; e.style.whiteSpace = e.style.whiteSpace || 'normal'; e.style.width = 'max-content'; e.style.maxWidth = 'none';
  const quebra = e.style.whiteSpace !== 'nowrap' && e.textContent.trim().includes(' '); if (quebra) { e.style.width = L + 'px'; }
  let t = parseFloat(getComputedStyle(e).fontSize); const w = () => quebra ? e.scrollWidth : e.getBoundingClientRect().width;
  if (e.hasAttribute('data-crescer')) { t = t * L / w(); t = Math.min(t, +(e.dataset.max || 520)); e.style.fontSize = t + 'px'; } while (w() > L + 1 && t > 34) { t -= 2; e.style.fontSize = t + 'px'; } if (e.hasAttribute('data-centro')) e.style.left = (innerWidth - e.getBoundingClientRect().width) / 2 + 'px'; } }"""
_BORRADAS = """async () => { const out = []; const nome = (u) => decodeURIComponent(u.split('/').pop());
  for (const i of document.querySelectorAll('img.recorte')) { const e = i.offsetWidth / i.naturalWidth; if (e > 1.4) out.push(nome(i.src) + ' ' + e.toFixed(1) + 'x'); }
  for (const e of document.querySelectorAll('div')) { const cs = getComputedStyle(e), m = cs.backgroundImage.match(/^url\\("(.*)"\\)$/); if (!m || m[1].startsWith('data:') || e.offsetWidth < 200) continue; const i = new Image(); i.src = m[1]; await i.decode().catch(() => {}); if (!i.naturalWidth) continue;
    const z = cs.backgroundSize.match(/^([\\d.]+)px/); const k = z ? z[1] / i.naturalWidth : Math.max(e.clientWidth / i.naturalWidth, e.clientHeight / i.naturalHeight); if (k > 1.9) out.push(nome(m[1]) + ' ' + k.toFixed(1) + 'x'); }
  return out; }"""
_LIVRES = """() => { const r = document.getElementById('recorte')?.getBoundingClientRect(); const f = (n) => { const g = document.createRange(); g.selectNodeContents(n); return [...g.getClientRects()].map(x => [x.left, x.top, x.right, x.bottom]); };
  return { r: r && [r.left, r.top, r.width, r.height], t: [...document.querySelectorAll('[data-livre]')].filter(e => e.textContent.trim()).map(e => ({ txt: e.textContent.trim().slice(0, 40), q: f(e), antes: !!(document.getElementById('recorte') && (e.compareDocumentPosition(document.getElementById('recorte')) & 4)) })) }; }"""


def _tapados(med: dict, alfa) -> list[str]:
    """Textos que ficam ATRÁS do recorte (e são cobertos por ele em mais de 2%)."""
    if not med.get("r") or alfa is None:
        return []
    x0, y0, w, hh = med["r"]
    out = []
    for t in med["t"]:
        if not t["antes"]:
            continue
        area = coberto = 0
        for a, b, c, d in t["q"]:
            ia, ib, ic, id_ = (max(0, int((a - x0) / w * alfa.shape[1])), max(0, int((b - y0) / hh * alfa.shape[0])),
                               min(alfa.shape[1], int((c - x0) / w * alfa.shape[1])), min(alfa.shape[0], int((d - y0) / hh * alfa.shape[0])))
            area += max(1, (c - a) * (d - b))
            if ic > ia and id_ > ib:
                coberto += float((alfa[ib:id_, ia:ic] > 90).sum()) * (w / alfa.shape[1]) * (hh / alfa.shape[0])
        if coberto / max(area, 1) > .02:
            out.append(t["txt"])
    return out


# Sem estes campos o layout perde a ideia e vira fundo liso + pessoa + título.
EXIGE = {
    **conceitos.EXIGE,
    "catalogo-classico": (("fotos", 3), ("destaque", 1), ("texto", 1), ("recorte", 1)),
    "foto-na-foto": (("fundo", 1), ("foto", 1), ("etiqueta_esq", 1), ("etiqueta_dir", 1), ("chamada", 1)),
    "mosaico": (("fotos", 4), ("titulo", 1), ("cor_nome", 1)),
    "frente-e-costas": (("titulo", 1), ("destaque", 1), ("recorte", 1), ("recorte2", 1), ("texto", 1)),
    "kit-duplo": (("destaque", 1), ("recorte", 1), ("recorte2", 1), ("preco", 1), ("condicao", 1), ("chamada", 1)),
    "grade-detalhes": (("fotos", 3), ("titulo", 1), ("texto", 1)),
    "oferta-dividida": (("destaque", 1), ("recorte", 1), ("preco", 1), ("condicao", 1), ("detalhe_foto", 1)),
    "palavra-gigante": (("palavra", 1), ("recorte", 1), ("detalhes", 2), ("chamada", 1)),
    "produto-detalhes": (("destaque", 1), ("recorte", 1), ("detalhes", 3)),
    "faixas": (("fotos", 4), ("recorte", 1), ("destaque", 1)),
    "cupom-sobre-foto": (("foto", 1), ("titulo", 1), ("oferta", 1)),
    "colagem": (("fotos", 3), ("destaque", 1), ("preco", 1)),
}


def incompleta(modelo: str, d: dict) -> list[str]:
    falta = []
    for campo, n in EXIGE[modelo]:
        v = d.get(campo)
        if not v or (n > 1 and (not isinstance(v, (list, tuple)) or len(v) < n)):
            falta.append(f"{campo} ({n} itens)" if n > 1 else campo)
    return falta


def montar(modelo: str, dados: dict, saida: Path, formato: str = "feed", html_em: Path | None = None) -> dict:
    """Desenha a peça. Devolve {"arquivo", "avisos": [...], "html"}."""
    if modelo not in MODELOS:
        raise ValueError(f"modelo desconhecido: {modelo}. Use um destes: {', '.join(MODELOS)}")
    W, H = FORMATOS.get(formato) or FORMATOS["feed"]
    if faltou := incompleta(modelo, dados):
        raise ValueError(f"este layout perde a ideia sem:  {'; '.join(faltou)}. Nome, preço e foto do produto vêm de `fotos_do_produto` (site do cliente); "
                         "condições, do pedido ou do site. Se o cliente não tem essa informação, escolha outro layout. Não invente")
    d = {"cor_clara": "#F1EDE6", "cor_marca": "#17130F", **{k: v for k, v in dados.items() if v not in (None, "")}}
    for k in ("cor_clara", "cor_marca"):
        if not re.fullmatch(r"#[0-9A-Fa-f]{6}", str(d[k])):
            raise ValueError(f"{k} precisa ser uma cor #RRGGBB")
    faltam = [str(x) for x in _arquivos(d) if not Path(str(x)).is_file()]
    if faltam:
        raise ValueError("não achei: " + ", ".join(faltam[:5]))
    if modelo in ("catalogo-classico", "frente-e-costas") and not dados.get("cor_clara"):
        d["cor_clara"] = "#FFFFFF" if modelo == "catalogo-classico" else "#DEDDDC"
    alfa, avisos = None, []
    if d.get("recorte2"):
        from PIL import Image
        with Image.open(d["recorte2"]) as im:
            if "A" not in im.getbands() or im.getchannel("A").getextrema()[0] > 200:
                raise ValueError("o campo recorte2 precisa de PNG sem fundo: passe a foto por `recortar` antes")
            d["_prop2"] = im.width / im.height
    if d.get("recorte"):
        import numpy as np
        from PIL import Image
        with Image.open(d["recorte"]) as im:
            if "A" not in im.getbands() or im.getchannel("A").getextrema()[0] > 200:
                raise ValueError("o campo recorte precisa de PNG sem fundo: passe a foto por `recortar` antes")
            if min(im.size) < 350:
                avisos.append(f"recorte pequeno ({im.width}x{im.height}): procure foto maior, vai ficar borrado")
            d["_prop"] = im.width / im.height
            a = im.getchannel("A")
            a.thumbnail((900, 900))
            alfa = np.asarray(a)
            cheio = alfa > 90
            d["_base"] = bool(cheio[-3:].any(0).mean() > .2)                 # corpo cortado embaixo (pessoa) ou peça inteira (produto)
            topo_ = cheio[: max(4, round(alfa.shape[0] * (.22 if d["_base"] else 1)))].any(0).nonzero()[0]
            d["_eixo"] = round(float(topo_.min() + topo_.max()) / 2 / alfa.shape[1], 3) if len(topo_) else .5
            d["_lados"] = [bool(cheio[:, :2].any(1).mean() > .12), bool(cheio[:, -2:].any(1).mean() > .12)]
    from playwright.sync_api import sync_playwright
    from haizen.producao.ferramentas import _navegador
    saida = Path(saida)
    saida.parent.mkdir(parents=True, exist_ok=True)
    html_em = html_em or saida.with_suffix(".html")
    html_em.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        b = _navegador(p)
        pg = b.new_page(viewport={"width": W, "height": H}, device_scale_factor=2)
        dx, tapados = 0, []
        for _ in range(9):
            html_em.write_text(_html(modelo, d, W, H, dx), encoding="utf-8")
            pg.goto(html_em.resolve().as_uri(), wait_until="load")
            pg.evaluate("() => document.fonts.ready")
            pg.evaluate(_AJUSTE)
            tapados = _tapados(pg.evaluate(_LIVRES), alfa)
            if not tapados:
                break
            dx += 28
        lado = pg.evaluate("() => { const r = document.querySelector('img.recorte')?.getBoundingClientRect(); return r ? [r.left, r.right] : null; }")
        if lado and d.get("_lados") and ((d["_lados"][0] and lado[0] > 4) or (d["_lados"][1] and lado[1] < W - 4)):
            avisos.append("a foto está cortada na lateral e o corte aparece na peça: use uma foto com o corpo inteiro na largura, ou encoste esse lado na borda (recorte_x, recorte_largura)")
        if tapados:
            avisos.append("a foto cobre o texto " + "; ".join(f'"{t}"' for t in tapados[:3]) + ": diminua recorte_largura ou mude recorte_x/recorte_y")
        import io
        from PIL import Image
        im = Image.open(io.BytesIO(pg.screenshot(type="png"))).convert("RGB").resize((W, H), Image.LANCZOS)
        im.save(saida, **({"quality": 95, "subsampling": 0} if saida.suffix.lower() in (".jpg", ".jpeg") else {}))
        miudos = pg.evaluate("() => [...document.querySelectorAll('p,span,i,b,s')].filter(e => e.children.length === 0 && e.textContent.trim().length > 2 && !e.closest('[aria-hidden]') && parseFloat(getComputedStyle(e).fontSize) < 24).map(e => e.textContent.trim().slice(0, 30))")
        fora = pg.evaluate("([W, H]) => [...document.querySelectorAll('[data-livre]')].filter(e => { const r = e.getBoundingClientRect(); return e.textContent.trim() && (r.left < 30 || r.right > W - 20 || r.bottom > H - 20); }).map(e => e.textContent.trim().slice(0, 30))", [W, H])
        borradas = pg.evaluate(_BORRADAS)
        if borradas:
            avisos.append("foto ampliada demais, vai sair borrada: " + "; ".join(borradas[:4]) + " (use foto maior, menos zoom ou recorte menor)")
        if miudos:
            avisos.append("letra miúda: " + "; ".join(miudos[:4]) + " (encurte o texto)")
        if fora:
            avisos.append("texto saindo da peça: " + "; ".join(fora[:4]) + " (encurte)")
        med = saida.parent / "fontes" / "medidas"
        med.mkdir(parents=True, exist_ok=True)
        (med / f"{saida.stem}.json").write_text(json.dumps({"layout": modelo, "avisos": avisos}, ensure_ascii=False), encoding="utf-8")
        b.close()
    return {"arquivo": str(saida), "avisos": avisos, "html": str(html_em)}


def _arquivos(d: dict) -> list:
    out = [d.get(k) for k in ("logo_escura", "logo_clara", "simbolo_claro", "simbolo_escuro", "recorte", "recorte2", "detalhe_foto") if d.get(k)]
    if d.get("foto"):
        out.append(d["foto"].get("foto") if isinstance(d["foto"], dict) else d["foto"])
    if d.get("fundo"):
        out.append(d["fundo"].get("foto") if isinstance(d["fundo"], dict) else d["fundo"])
    for k in ("fotos", "detalhes", "itens"):
        out += [x.get("foto") if isinstance(x, dict) else x for x in d.get(k) or []]
    return [x for x in out if x]


_RECURSO = {"foto-na-palavra": "foto dentro da palavra", "tom-sobre-tom": "tudo no tom do produto", "duas-metades": "dia e noite no mesmo herói", "encaixe": "silhueta que falta",
            "ritmo": "repetição com quebra", "no-meio": "herói como sinal da frase",
            "catalogo-classico": "tira de fotos e produto grande", "foto-na-foto": "foto emoldurada sobre o tecido", "mosaico": "cartela de cor", "frente-e-costas": "duas pessoas recortadas",
            "kit-duplo": "dois produtos sobrepostos", "grade-detalhes": "nove closes",
            "oferta-dividida": "painel dividido e fita", "palavra-gigante": "palavra atrás da pessoa", "produto-detalhes": "círculos de detalhe", "faixas": "faixas em preto e branco",
            "cupom-sobre-foto": "cupom picotado", "colagem": "três molduras"}


def anotar_direcao(pasta: Path, modelo: str, d: dict) -> None:
    """Linguagem e assinatura saem do próprio layout: o agente não precisa preencher ficha."""
    f = Path(pasta) / "fontes" / "direcao.md"
    try:
        texto = f.read_text(encoding="utf-8")
    except OSError:
        texto = ""
    novas = []
    if not re.search(r"(?im)^\W*linguagem:", texto):
        novas.append("Linguagem: produzida")
    if not re.search(r"(?im)^\W*assinatura:", texto):
        titulo = " ".join(str(d.get(k) or "") for k in ("titulo", "destaque", "palavra")).replace(";", ",").replace("=", " ").strip()
        novas.append(f"Assinatura: composição={modelo}; título={titulo or modelo}; fundo={d.get('cor_clara') or 'claro'}; recurso={_RECURSO[modelo]}; cor={d.get('cor_marca') or 'preto'}")
    if novas:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("\n".join(novas) + "\n" + texto, encoding="utf-8")


def da_marca(pasta: Path, kit: dict, nome: str) -> dict:
    """Logo (versão clara e escura), símbolo e cores do kit, prontos para os layouts."""
    import numpy as np
    from PIL import Image
    destino = Path(pasta) / "fontes" / "marca"
    out: dict = {"marca": nome}
    if nome:
        out["fita"] = nome
    for f in kit.get("logos") or []:
        f = Path(f)
        if f.suffix.lower() != ".png" or not f.is_file():
            continue
        try:
            im = Image.open(f).convert("RGBA")
            a = np.asarray(im.getchannel("A"))
            if a.min() > 200:                         # logo com fundo: não serve para sobrepor
                continue
            im = im.crop(im.getchannel("A").point(lambda v: 255 if v > 10 else 0).getbbox())
            im.thumbnail((1600, 1600))
        except Exception:  # noqa: BLE001
            continue
        destino.mkdir(parents=True, exist_ok=True)
        alfa = im.getchannel("A")
        rgb = np.asarray(im.convert("RGB"))[np.asarray(alfa) > 120]
        lum = float(rgb.mean()) / 255 if len(rgb) else 0
        mono = len(rgb) and float(np.abs(rgb.astype(int) - rgb.mean(axis=1, keepdims=True)).mean()) < 9
        for chave, cor, serve in (("logo_escura", (23, 19, 15), lum < .6), ("logo_clara", (255, 255, 255), lum > .75)):
            if chave in out:
                continue
            if serve or mono:                         # logo de uma cor só: a outra versão é a mesma forma
                v = im if serve else Image.merge("RGBA", (*[Image.new("L", im.size, c) for c in cor], alfa))
                v.save(destino / f"{chave}.png")
                out[chave] = str(destino / f"{chave}.png")
        # símbolo = a parte antes do primeiro vão largo (marca + nome lado a lado)
        cols = np.asarray(alfa).max(0) > 20
        vao = next((m.start() for m in re.finditer(r"0{%d,}" % max(4, im.width // 45), "".join("1" if c else "0" for c in cols))), 0)
        if mono and "simbolo_claro" not in out and im.width > im.height * 1.6 and im.height * .5 < vao < im.width * .6:
            s = alfa.crop((0, 0, vao, im.height))
            for chave, cor in (("simbolo_claro", (255, 255, 255)), ("simbolo_escuro", (23, 19, 15))):
                Image.merge("RGBA", (*[Image.new("L", s.size, c) for c in cor], s)).save(destino / f"{chave}.png")
                out[chave] = str(destino / f"{chave}.png")
        if "logo_escura" in out and "logo_clara" in out:
            break
    cor = next((c for c in kit.get("cores") or [] if re.fullmatch(r"#[0-9A-Fa-f]{6}", str(c)) and .012 < _lum(c) < .35 and _viva(c)), "")
    if cor:
        out["cor_marca"] = cor
    return out


def _viva(c: str) -> bool:
    v = [int(c[i:i + 2], 16) for i in (1, 3, 5)]
    return max(v) - min(v) > 45

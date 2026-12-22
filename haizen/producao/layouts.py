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
FORMATOS = {"feed": (1080, 1350), "stories": (1080, 1920), "quadrado": (1080, 1080)}
MODELOS = {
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
*{margin:0;padding:0;box-sizing:border-box}html,body{width:%(W)dpx;height:%(H)dpx;overflow:hidden}
body{position:relative;font-family:Outfit,Arial;-webkit-font-smoothing:antialiased;color:var(--t)}
.a{position:absolute}.logo{position:absolute;object-fit:contain;object-position:left center}
.recorte{position:absolute;display:block}.sombra{filter:drop-shadow(0 26px 34px rgba(20,12,8,.28))}
.preco{display:flex;align-items:flex-start;line-height:.76;font-family:Archivo;font-weight:750;letter-spacing:-.055em}.preco i{font:600 .19em/1 Outfit;letter-spacing:0;margin:.06em .12em 0 0}.preco u{text-decoration:none;font-size:.3em;letter-spacing:-.02em;line-height:.8}
.de{font-size:32px;font-weight:400;opacity:.75}.de s{text-decoration-thickness:3px;text-decoration-color:#D5303E}
.fita{position:absolute;left:-60px;width:1240px;height:58px;overflow:hidden;box-shadow:0 10px 24px rgba(0,0,0,.22)}.fita div{display:flex;align-items:center;gap:26px;height:58px;white-space:nowrap;font:700 25px Archivo;letter-spacing:.08em}.fita span{font-size:20px}
.cupom{position:relative;display:inline-block;padding:20px 32px;font-weight:600;font-size:31px;line-height:1.15;border-radius:14px;-webkit-mask:radial-gradient(circle 12px at 0 50%%,#0000 98%%,#000) left/51%% 100%% no-repeat,radial-gradient(circle 12px at 100%% 50%%,#0000 98%%,#000) right/51%% 100%% no-repeat}
.bolha{display:flex;align-items:center;gap:20px}.bolha div{flex:none;border-radius:50%%;background-size:cover;border:6px solid var(--c);box-shadow:0 0 0 2px var(--p),0 14px 26px rgba(20,12,8,.18)}.bolha p{font-size:27px;font-weight:500;line-height:1.12}
.sobre{font:700 26px Archivo;letter-spacing:.14em;text-transform:uppercase}
.gde{font-family:Archivo;font-weight:850;font-stretch:88%%;letter-spacing:-.035em;line-height:.86;text-transform:uppercase}
.luz{position:absolute;inset:0;background:radial-gradient(75%% 55%% at 62%% 38%%,rgba(255,255,255,.55),transparent 70%%),linear-gradient(180deg,transparent 60%%,rgba(40,24,14,.16))}
.vert{position:absolute;writing-mode:vertical-rl;font:600 25px Archivo;letter-spacing:.2em;text-transform:uppercase}
"""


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
        if ate and d.get("_prop"):                    # corpo cortado: tem que chegar até a borda (ou até a barra)
            larg = max(larg, round((ate - y) * d["_prop"]) + 4)
        return f'<img id="recorte" class="recorte {classe}" src="{rec}" style="width:{lr or larg}px;left:{x + xr}px;top:{y + yr}px">' if rec else ""
    base = f"body{{--c:{c};--p:{p};--t:{tc};background:{c}}}"
    if modelo == "oferta-dividida":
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
    else:
        raise ValueError(f"modelo desconhecido: {modelo}. Use um destes: {', '.join(MODELOS)}")
    css = _CSS % {"o": (FONTES / "outfit.woff2").as_uri(), "a": (FONTES / "archivo.woff2").as_uri(), "W": W, "H": H}
    return f'<!doctype html><html lang="pt-BR"><meta charset="utf-8"><style>{css}{base}</style><body>{corpo}</body></html>'


# Ajusta o tamanho do texto marcado para caber na largura (ou crescer até ela).
_AJUSTE = """() => { for (const e of document.querySelectorAll('[data-larg]')) { const L = +e.dataset.larg; e.style.whiteSpace = e.style.whiteSpace || 'normal'; e.style.width = 'max-content'; e.style.maxWidth = 'none';
  const quebra = e.style.whiteSpace !== 'nowrap' && e.textContent.trim().includes(' '); if (quebra) { e.style.width = L + 'px'; }
  let t = parseFloat(getComputedStyle(e).fontSize); const w = () => quebra ? e.scrollWidth : e.getBoundingClientRect().width;
  if (e.hasAttribute('data-crescer')) { t = t * L / w(); e.style.fontSize = Math.min(t, 520) + 'px'; } while (w() > L + 1 && t > 34) { t -= 2; e.style.fontSize = t + 'px'; } } }"""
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


def montar(modelo: str, dados: dict, saida: Path, formato: str = "feed", html_em: Path | None = None) -> dict:
    """Desenha a peça. Devolve {"arquivo", "avisos": [...], "html"}."""
    if modelo not in MODELOS:
        raise ValueError(f"modelo desconhecido: {modelo}. Use um destes: {', '.join(MODELOS)}")
    W, H = FORMATOS.get(formato) or FORMATOS["feed"]
    d = {"cor_clara": "#F1EDE6", "cor_marca": "#17130F", **{k: v for k, v in dados.items() if v not in (None, "")}}
    for k in ("cor_clara", "cor_marca"):
        if not re.fullmatch(r"#[0-9A-Fa-f]{6}", str(d[k])):
            raise ValueError(f"{k} precisa ser uma cor #RRGGBB")
    faltam = [str(x) for x in _arquivos(d) if not Path(str(x)).is_file()]
    if faltam:
        raise ValueError("não achei: " + ", ".join(faltam[:5]))
    alfa, avisos = None, []
    if d.get("recorte"):
        import numpy as np
        from PIL import Image
        with Image.open(d["recorte"]) as im:
            if "A" not in im.getbands() or im.getchannel("A").getextrema()[0] > 200:
                raise ValueError("o campo recorte precisa de PNG sem fundo: passe a foto por `recortar` antes")
            if min(im.size) < 700:
                avisos.append(f"recorte pequeno ({im.width}x{im.height}): procure foto maior, vai ficar borrado")
            d["_prop"] = im.width / im.height
            a = im.getchannel("A")
            a.thumbnail((900, 900))
            alfa = np.asarray(a)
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
        if tapados:
            avisos.append("a foto cobre o texto " + "; ".join(f'"{t}"' for t in tapados[:3]) + ": diminua recorte_largura ou mude recorte_x/recorte_y")
        import io
        from PIL import Image
        im = Image.open(io.BytesIO(pg.screenshot(type="png"))).convert("RGB").resize((W, H), Image.LANCZOS)
        im.save(saida, **({"quality": 95, "subsampling": 0} if saida.suffix.lower() in (".jpg", ".jpeg") else {}))
        miudos = pg.evaluate("() => [...document.querySelectorAll('p,span,i,b,s')].filter(e => e.children.length === 0 && e.textContent.trim().length > 2 && !e.closest('[aria-hidden]') && parseFloat(getComputedStyle(e).fontSize) < 24).map(e => e.textContent.trim().slice(0, 30))")
        fora = pg.evaluate("([W, H]) => [...document.querySelectorAll('[data-livre]')].filter(e => { const r = e.getBoundingClientRect(); return e.textContent.trim() && (r.left < 30 || r.right > W - 20 || r.bottom > H - 20); }).map(e => e.textContent.trim().slice(0, 30))", [W, H])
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
    out = [d.get(k) for k in ("logo_escura", "logo_clara", "simbolo_claro", "simbolo_escuro", "recorte", "foto", "detalhe_foto") if d.get(k)]
    for k in ("fotos", "detalhes"):
        out += [x.get("foto") if isinstance(x, dict) else x for x in d.get(k) or []]
    return [x for x in out if x]


_RECURSO = {"oferta-dividida": "painel dividido e fita", "palavra-gigante": "palavra atrás da pessoa", "produto-detalhes": "círculos de detalhe", "faixas": "faixas em preto e branco",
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

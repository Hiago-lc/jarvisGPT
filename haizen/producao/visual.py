"""Ferramentas de direção de arte: ver referências de verdade, montar pranchas,
recortar produto do fundo, tratar foto e conferir vídeo numa folha de contato.

    python visual.py referencias "anuncio clinica estetica" --pasta fontes/referencias [--video]
    python visual.py ver-site URL saida.jpg [--largura 1440 --altura 2200]
    python visual.py baixar saida_dir URL [URL...]
    python visual.py prancha saida.jpg img1 img2 ... [--colunas 3 --legendas]
    python visual.py contato video.mp4 saida.jpg [--quadros 12]
    python visual.py recortar foto.jpg saida.png
    python visual.py tratar foto.jpg saida.jpg --estilo vivo|quente|frio|pb|cinema|suave [--granulado 0.04]

Tudo roda neste PC. As referências são só para estudo interno (prancha de
direção): nunca copie uma peça de outra marca.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

_RAIZ = str(Path(__file__).resolve().parents[2])
if _RAIZ not in sys.path:                      # roda como programa: sem isto, haizen e core não são achados
    sys.path.insert(0, _RAIZ)
from haizen.producao import foco  # noqa: E402

_AQUI = Path(__file__).resolve().parent
if str(_AQUI.parents[1]) not in sys.path:
    sys.path.insert(0, str(_AQUI.parents[1]))

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/130.0 Safari/537.36")

# Onde procurar: o que é anúncio de verdade (Biblioteca de Anúncios da Meta) e o
# que é direção de arte premiada (Behance, Dribbble, Pinterest).
FONTES = {
    "meta_ads": "https://www.facebook.com/ads/library/?active_status=active&ad_type=all&country=BR&media_type=image"
                "&search_type=keyword_unordered&q={q}",
    "behance": "https://www.behance.net/search/projects?search={q}",
    "dribbble": "https://dribbble.com/search/{q_traco}",
    "pinterest": "https://br.pinterest.com/search/pins/?q={q}",
    "designspiration": "https://www.designspiration.com/search/saves/?q={q}",
}
FONTES_VIDEO = {
    "meta_ads": "https://www.facebook.com/ads/library/?active_status=active&ad_type=all&country=BR&media_type=video"
                "&search_type=keyword_unordered&q={q}",
    "behance": "https://www.behance.net/search/projects?search={q}%20motion%20design",
    "dribbble": "https://dribbble.com/search/{q_traco}-motion",
    "pinterest": "https://br.pinterest.com/search/pins/?q={q}%20motion%20design",
}

# Esconde avisos de cookie, janelas de login e barras fixas antes da captura.
_LIMPAR_CSS = """
[role="dialog"], [aria-modal="true"], #onetrust-banner-sdk, .cookie, [class*="cookie"], [id*="cookie"],
[class*="Cookie"], [data-test-id="signup"], [data-test-id="fullPageSignupModal"], .signup-overlay,
[class*="login-modal"], [class*="LoginModal"], [class*="Modal__overlay"], div[data-testid="unauth-modal"]
{ display: none !important; }
html, body { overflow: auto !important; }
"""


def _navegador(p):
    for canal in ("chrome", "msedge", None):
        try:
            return p.chromium.launch(**({"channel": canal} if canal else {}))
        except Exception:  # noqa: BLE001
            continue
    sys.exit("ERRO: nenhum navegador disponível. Rode: python -m playwright install chromium")


def _reduzir(origem: Path, destino: Path, largura: int = 1400, qualidade: int = 82) -> Path:
    """JPG mais leve para abrir com Read (o que importa é ver a composição)."""
    from PIL import Image
    im = Image.open(origem).convert("RGB")
    if im.width > largura:
        im = im.resize((largura, int(im.height * largura / im.width)), Image.LANCZOS)
    if im.height > 2600:
        im = im.crop((0, 0, im.width, 2600))
    im.save(destino, "JPEG", quality=qualidade, optimize=True)
    return destino


def _capturar(page, url: str, saida: Path, altura: int, rolar: int = 3, limite: int = 30) -> list[str]:
    page.goto(url, wait_until="domcontentloaded", timeout=45000)
    page.wait_for_timeout(3500)
    page.add_style_tag(content=_LIMPAR_CSS)
    ultimo = -1
    for _ in range(rolar):                                  # carrega as imagens "preguiçosas"
        page.mouse.wheel(0, 1400)
        page.wait_for_timeout(900)
        pos = page.evaluate("Math.round(window.scrollY + window.innerHeight)")
        if pos == ultimo:                                   # chegou ao fim da página
            break
        ultimo = pos
    page.evaluate("window.scrollTo(0, 0)")
    page.wait_for_timeout(800)
    page.add_style_tag(content=_LIMPAR_CSS)
    bruto = saida.with_suffix(".bruto.png")
    page.screenshot(path=str(bruto), full_page=True)
    _reduzir(bruto, saida)
    bruto.unlink(missing_ok=True)
    # As imagens grandes da página, para baixar em alta as que valerem a pena.
    urls = page.evaluate("""() => [...document.images]
        .filter(i => (i.naturalWidth || i.width) >= 300 && (i.naturalHeight || i.height) >= 300)
        .map(i => {                                   // a maior versão do srcset (Behance guarda até 1400/original)
          const cands = (i.srcset || '').split(',').map(c => c.trim().split(/\\s+/)).filter(c => c[0]);
          cands.sort((a, b) => (parseInt(b[1]) || 0) - (parseInt(a[1]) || 0));
          return (cands[0] && cands[0][0]) || i.currentSrc || i.src;
        }).filter(s => s && s.startsWith('http'))""")
    return list(dict.fromkeys(urls))[:limite]


def _pins_api(tema: str, n: int) -> list[dict]:
    """Busca de dados do próprio Pinterest (sem login). De IPs de servidor ele costuma responder 403."""
    fonte = f"/search/pins/?q={urllib.parse.quote(tema)}&rs=typed"
    dados = {"options": {"query": tema, "scope": "pins", "rs": "typed", "redux_normalize_feed": True,
                         "source_url": fonte, "page_size": 40}, "context": {}}
    url = ("https://br.pinterest.com/resource/BaseSearchResource/get/?" +
           urllib.parse.urlencode({"source_url": fonte, "data": json.dumps(dados, separators=(",", ":"))}))
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json, text/javascript, */*",
                                               "X-Requested-With": "XMLHttpRequest", "X-Pinterest-AppState": "active",
                                               "X-Pinterest-Source-Url": fonte, "Accept-Language": "pt-BR,pt;q=0.9"})
    with urllib.request.urlopen(req, timeout=40) as r:
        bruto = json.loads(r.read())
    resultados = ((bruto.get("resource_response") or {}).get("data") or {}).get("results") or []
    pins = []
    for it in resultados:
        imgs = it.get("images") or {}
        alta = (imgs.get("736x") or imgs.get("orig") or {}).get("url")
        if alta and not it.get("is_promoted"):
            pins.append({"url": alta, "orig": (imgs.get("orig") or {}).get("url") or alta,
                         "titulo": (it.get("grid_title") or it.get("title") or it.get("description") or "")[:90],
                         "link": f"https://br.pinterest.com/pin/{it.get('id')}/" if it.get("id") else ""})
        if len(pins) >= n:
            break
    return pins


def pins_do_html_de_busca(html: str, n: int, dominio: str = "pinterest") -> list[dict]:
    """Imagens do Pinterest numa página de resultados de busca de imagens (Bing): cada resultado traz um
    JSON com murl (a imagem) e purl (a página do pin)."""
    import html as h
    pins, vistos = [], set()
    for bloco in re.findall(r'\bm="(\{[^"]*?\})"', html):
        try:
            d = json.loads(h.unescape(bloco))
        except ValueError:
            continue
        img, pag = d.get("murl") or "", d.get("purl") or ""
        if dominio == "pinterest" and "pinimg.com" not in img and "pinterest." not in pag:
            continue
        if dominio != "pinterest" and dominio not in urllib.parse.urlparse(pag).netloc:
            continue
        alta = re.sub(r"pinimg\.com/(\d+x\d*|originals)/", "pinimg.com/736x/", img)
        if alta in vistos:
            continue
        vistos.add(alta)
        pins.append({"url": alta, "orig": img, "titulo": (d.get("t") or "")[:90], "link": pag})
        if len(pins) >= n:
            break
    return pins


def _pins_por_busca(tema: str, n: int) -> list[dict]:
    """Pins do Pinterest achados pela busca de imagens do Bing (o Pinterest bloqueia o acesso direto de
    servidores, mas as imagens em i.pinimg.com abrem normalmente). Várias páginas e duas formas de
    perguntar, até juntar n pins."""
    pins: list[dict] = []
    vistos: set[str] = set()
    for consulta in (f"site:pinterest.com {tema}", f"{tema} pinterest"):
        for inicio in (0, 35, 70, 105):
            q = urllib.parse.urlencode({"q": consulta, "first": inicio, "count": 35, "mmasync": 1,
                                        "qft": "+filterui:imagesize-large"})
            req = urllib.request.Request(f"https://www.bing.com/images/async?{q}",
                                         headers={"User-Agent": UA, "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8"})
            try:
                with urllib.request.urlopen(req, timeout=40) as r:
                    html = r.read().decode("utf-8", "replace")
            except Exception:  # noqa: BLE001
                break
            novos = [x for x in pins_do_html_de_busca(html, 200) if x["url"] not in vistos]
            if not novos and inicio:
                break
            for x in novos:
                vistos.add(x["url"])
                pins.append(x)
            if len(pins) >= n:
                return pins[:n]
    return pins[:n]


def _do_site(dominio: str, tema: str, n: int) -> list[dict]:
    """Peças de um site de design (Behance, Designi) pela busca de imagens: vem a arte, não a página."""
    q = urllib.parse.urlencode({"q": f"site:{dominio} {tema}", "first": 0, "count": 35, "mmasync": 1, "qft": "+filterui:imagesize-large"})
    req = urllib.request.Request(f"https://www.bing.com/images/async?{q}", headers={"User-Agent": UA, "Accept-Language": "pt-BR,pt;q=0.9"})
    with urllib.request.urlopen(req, timeout=40) as r:
        pins = pins_do_html_de_busca(r.read().decode("utf-8", "replace"), 60, dominio)
    return [{**p, "fonte": dominio.split(".")[0]} for p in foco.ordenar(pins, tema)[:n]]


def _arq_vistos() -> Path | None:
    try:
        from core.data_paths import data_dir
        return Path(data_dir()) / "repertorio_vistos.json"
    except Exception:  # noqa: BLE001
        return None


def _novos_primeiro(pins: list[dict], n: int, dias: int = 45) -> list[dict]:
    """Os pins que nenhuma busca recente mostrou vêm antes: a mesma palavra não traz sempre a mesma grade."""
    arq, agora = _arq_vistos(), time.time()
    try:
        vistos = {u: q for u, q in json.loads(arq.read_text(encoding="utf-8")).items() if agora - q < dias * 86400}
    except (OSError, ValueError, AttributeError):
        vistos = {}
    pins = sorted(pins, key=lambda p: vistos.get(p["url"], 0))[:n]      # estável: entre iguais, a ordem do site
    if arq:
        try:
            vistos.update({p["url"]: agora for p in pins})
            arq.parent.mkdir(parents=True, exist_ok=True)
            arq.write_text(json.dumps(dict(sorted(vistos.items(), key=lambda x: -x[1])[:6000])), encoding="utf-8")
        except OSError:
            pass
    return pins


def _pinterest(tema: str, pasta: Path, n: int = 16, sites: tuple = ()) -> dict:
    """Pinterest: baixa os pins do tema em boa resolução e monta uma grade numerada para o agente VER.
    Tenta a busca do próprio Pinterest e, se ele bloquear (comum em servidor), acha os pins pela busca
    de imagens."""
    import concurrent.futures as cf
    from PIL import Image, ImageDraw
    pins, motivos = [], []
    for nome, f in (("pinterest", _pins_api), ("busca de imagens", _pins_por_busca)):
        try:
            # Só o começo da lista: mais fundo o site foge do assunto. Entre esses, os ainda não vistos primeiro.
            pins = _novos_primeiro(foco.ordenar(f(tema, 40), tema)[:n + 12], n + 4)
        except Exception as e:  # noqa: BLE001
            motivos.append(f"{nome}: {str(e)[:80]}")
            pins = []
        if pins:
            break
    outros = [x for x in (_tenta(lambda s: _do_site(s, tema, 5), s) for s in sites) if x]
    if outros:
        extra = [p for grupo in outros for p in grupo]
        pins, n = pins[:n - 4] + extra, max(n, n - 4 + len(extra))
    if not pins:
        raise RuntimeError("o Pinterest não devolveu pins para esse tema (" + "; ".join(motivos) + ")")
    destino = pasta / f"pinterest-{_slug(tema)}"
    destino.mkdir(parents=True, exist_ok=True)

    def baixa(ix_pin):
        ix, pin = ix_pin
        arq = destino / f"pin-{ix:02d}.jpg"
        for u in dict.fromkeys([pin["url"], pin.get("orig") or pin["url"]]):
            try:
                r = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=40)
                arq.write_bytes(r.read())
                Image.open(arq).verify()
                pin["arquivo"] = str(arq)
                return arq
            except Exception:  # noqa: BLE001
                arq.unlink(missing_ok=True)
        return None

    with cf.ThreadPoolExecutor(6) as ex:
        list(ex.map(lambda x: _tenta(baixa, x), enumerate(pins, 1)))
    pins = [p_ for p_ in pins if p_.get("arquivo")][:n]
    if not pins:
        raise RuntimeError("achei os pins, mas nenhuma imagem baixou (" + "; ".join(motivos) + ")")
    # grade numerada (4 colunas), para olhar tudo de uma vez
    col, larg = 4, 340
    miniaturas = []
    for i, pin in enumerate(pins, 1):
        im = Image.open(pin["arquivo"]).convert("RGB")
        im = im.resize((larg, max(1, round(im.height * larg / im.width))), Image.LANCZOS)
        ImageDraw.Draw(im).rectangle((0, 0, 38, 30), fill=(0, 0, 0))
        ImageDraw.Draw(im).text((8, 6), str(i), fill=(255, 255, 255))
        miniaturas.append(im)
    alturas = [0] * col
    pos = []
    for im in miniaturas:
        c = alturas.index(min(alturas))
        pos.append((c * (larg + 8), alturas[c]))
        alturas[c] += im.height + 8
    grade = Image.new("RGB", (col * (larg + 8), max(alturas) or 10), (245, 245, 245))
    for im, xy in zip(miniaturas, pos):
        grade.paste(im, xy)
    saida = pasta / f"ref-pinterest-{_slug(tema)}.jpg"
    grade.save(saida, quality=85)
    (destino / "pins.json").write_text(json.dumps(pins, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"arquivo": str(saida), "pins": pins}


def _tenta(f, x):
    try:
        return f(x)
    except Exception:  # noqa: BLE001
        return None


def referencias(a) -> None:
    """Abre as melhores fontes de referência para o tema e captura o que aparece."""
    from playwright.sync_api import sync_playwright
    pasta = Path(a.pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    tema = " ".join(a.tema).strip()
    q = urllib.parse.quote(tema)
    q_traco = urllib.parse.quote(re.sub(r"\s+", "-", tema.lower()))
    fontes = FONTES_VIDEO if a.video else FONTES
    escolhidas = [f for f in (a.fontes.split(",") if a.fontes else fontes) if f in fontes or f == "designi"]
    resultado = {"tema": tema, "capturas": [], "imagens": {}, "falhas": {}}
    if "pinterest" in escolhidas:
        try:
            sites = tuple(d for f, d in (("designi", "designi.com.br"), ("behance", "behance.net")) if f in escolhidas and not a.video)
            pin = _pinterest(tema + (" motion design" if a.video else ""), pasta, sites=sites)
            resultado["capturas"].append({"fonte": "pinterest", "url": "pinterest (busca)", "arquivo": pin["arquivo"]})
            resultado["imagens"]["pinterest"] = [p_["orig"] for p_ in pin["pins"]]
            resultado["pinterest"] = pin["pins"]
            ja = {"pinterest", *(p_.get("fonte") for p_ in pin["pins"])}      # já veio na grade: não captura a página de novo
            escolhidas = [f for f in escolhidas if f not in ja]
        except Exception as e:  # noqa: BLE001
            resultado["falhas"]["pinterest (busca)"] = str(e)[:200]      # tenta a página abaixo
    with sync_playwright() as p:
        b = _navegador(p)
        ctx = b.new_context(viewport={"width": 1440, "height": 1800}, user_agent=UA, locale="pt-BR")
        for nome in [f for f in escolhidas if f in fontes]:
            url = fontes[nome].format(q=q, q_traco=q_traco)
            saida = pasta / f"ref-{nome}-{_slug(tema)}.jpg"
            page = ctx.new_page()
            try:
                imgs = _capturar(page, url, saida, 1800, limite=60)
                texto = (page.inner_text("body") or "")[:3000].lower() if page else ""
                if len(imgs) < 3 or any(x in texto for x in ("verify you are human", "verifique se você é humano",
                                                              "captcha", "access denied", "unusual traffic")):
                    raise RuntimeError(f"página bloqueada ou sem resultados ({len(imgs)} imagens): use as outras fontes")
                resultado["capturas"].append({"fonte": nome, "url": url, "arquivo": str(saida)})
                resultado["imagens"][nome] = [x["url"] for x in _novos_primeiro([{"url": i} for i in imgs], 24)]
            except Exception as e:  # noqa: BLE001
                resultado["falhas"][nome] = str(e)[:200]
            finally:
                page.close()
        b.close()
    (pasta / f"referencias-{_slug(tema)}.json").write_text(json.dumps(resultado, ensure_ascii=False, indent=1),
                                                           encoding="utf-8")
    for c in resultado["capturas"]:
        print(f"OK {c['fonte']}: {c['arquivo']}")
    if resultado.get("pinterest"):
        print(f"   Pinterest: {len(resultado['pinterest'])} pins em alta na pasta "
              f"{Path(resultado['pinterest'][0]['arquivo']).parent} (pin-NN.jpg = número na grade)")
    for n, e in resultado["falhas"].items():
        print(f"FALHOU {n}: {e}")
    print(f"Links das imagens (para baixar em alta com 'baixar'): {pasta / ('referencias-' + _slug(tema) + '.json')}")


def ver_site(a) -> None:
    from playwright.sync_api import sync_playwright
    saida = Path(a.saida)
    saida.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        b = _navegador(p)
        ctx = b.new_context(viewport={"width": a.largura, "height": a.altura}, user_agent=UA, locale="pt-BR")
        page = ctx.new_page()
        imgs = _capturar(page, a.url, saida, a.altura, rolar=40, limite=60)
        b.close()
    print(f"OK {saida}")
    if imgs:
        print(f"Imagens grandes na página ({len(imgs)}; baixe as peças com baixar_imagens):\n" + "\n".join(imgs))


def baixar(a) -> None:
    pasta = Path(a.pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    for url in a.urls:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": url})
            with urllib.request.urlopen(req, timeout=40) as r:
                dados = r.read(25_000_000)
                tipo = r.headers.get("Content-Type", "")
            ext = ".png" if "png" in tipo else ".webp" if "webp" in tipo else ".jpg"
            destino = pasta / f"ref-{hashlib.md5(url.encode()).hexdigest()[:10]}{ext}"
            destino.write_bytes(dados)
            if ext == ".webp":
                from PIL import Image
                Image.open(destino).convert("RGB").save(destino.with_suffix(".jpg"), quality=90)
                destino.unlink()
                destino = destino.with_suffix(".jpg")
            print(f"OK {destino}")
        except Exception as e:  # noqa: BLE001
            print(f"FALHOU {url[:90]}: {e}")


def prancha(a) -> None:
    """Junta várias imagens numa prancha só (mais barato de ver e comparar)."""
    from PIL import Image, ImageDraw, ImageFont
    arquivos = [Path(x) for x in a.imagens if Path(x).is_file()]
    if not arquivos:
        sys.exit("ERRO: nenhuma imagem encontrada")
    col = max(1, min(a.colunas, len(arquivos)))
    larg_cel = max(200, a.largura // col)
    cels = []
    for f in arquivos:
        im = Image.open(f).convert("RGB")
        im.thumbnail((larg_cel - 16, int((larg_cel - 16) * 1.6)), Image.LANCZOS)
        cels.append((f, im))
    linhas = [cels[i:i + col] for i in range(0, len(cels), col)]
    alt_leg = 34 if a.legendas else 0
    alturas = [max(im.height for _, im in ln) + 16 + alt_leg for ln in linhas]
    tela = Image.new("RGB", (larg_cel * col, sum(alturas)), (24, 24, 27))
    d = ImageDraw.Draw(tela)
    try:
        fonte = ImageFont.truetype("arial.ttf", 18)
    except OSError:
        fonte = ImageFont.load_default()
    y = 0
    for ln, h in zip(linhas, alturas):
        for i, (f, im) in enumerate(ln):
            x = i * larg_cel + (larg_cel - im.width) // 2
            tela.paste(im, (x, y + 8))
            if a.legendas:
                d.text((i * larg_cel + 10, y + 8 + im.height + 6), f.stem[:48], fill=(220, 220, 220), font=fonte)
        y += h
    saida = Path(a.saida)
    saida.parent.mkdir(parents=True, exist_ok=True)
    tela.save(saida, "JPEG", quality=85)
    print(f"OK {saida} ({len(arquivos)} imagens)")


def contato(a) -> None:
    """Folha de contato do vídeo: N quadros em grade, com o tempo de cada um."""
    from PIL import Image, ImageDraw, ImageFont

    from haizen.producao.ferramentas import ffmpeg, _duracao
    video = Path(a.video)
    dur = _duracao(video) or 10.0
    n = max(4, min(30, a.quadros))
    with tempfile.TemporaryDirectory() as tmp:
        quadros = []
        for i in range(n):
            t = min(dur - 0.05, (i + 0.5) * dur / n)
            alvo = Path(tmp) / f"q{i:02d}.jpg"
            subprocess.run([ffmpeg(), "-nostdin", "-y", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", str(video),
                            "-frames:v", "1", "-vf", "scale=360:-2", str(alvo)], stdin=subprocess.DEVNULL,
                           capture_output=True, timeout=120)
            if alvo.is_file():
                quadros.append((t, Image.open(alvo).convert("RGB")))
        if not quadros:
            sys.exit("ERRO: não consegui extrair quadros do vídeo")
        col = 6 if n > 8 else 4
        w, h = quadros[0][1].size
        linhas = (len(quadros) + col - 1) // col
        tela = Image.new("RGB", (col * (w + 8) + 8, linhas * (h + 36) + 8), (20, 20, 22))
        d = ImageDraw.Draw(tela)
        try:
            fonte = ImageFont.truetype("arial.ttf", 20)
        except OSError:
            fonte = ImageFont.load_default()
        for i, (t, im) in enumerate(quadros):
            x, y = 8 + (i % col) * (w + 8), 8 + (i // col) * (h + 36)
            tela.paste(im, (x, y))
            d.text((x + 4, y + h + 6), f"{t:05.2f}s", fill=(230, 230, 230), font=fonte)
        saida = Path(a.saida)
        saida.parent.mkdir(parents=True, exist_ok=True)
        tela.save(saida, "JPEG", quality=85)
    print(f"OK {saida} ({len(quadros)} quadros de {dur:.1f}s)")


def _rembg():
    try:
        from rembg import new_session, remove
        return new_session, remove
    except ImportError:
        subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "rembg[cpu]"], stdin=subprocess.DEVNULL,
                       capture_output=True, timeout=1800)
        import importlib
        importlib.invalidate_caches()
        try:
            from rembg import new_session, remove
            return new_session, remove
        except ImportError:
            sys.exit("ERRO: não consegui instalar o rembg (recorte de fundo). Rode: pip install \"rembg[cpu]\"")


def limpar_recorte(im):
    """Arruma o recorte sem comer o produto:
    - preenche os furos dentro do objeto (o modelo deixa meio transparente o que tem cor parecida com o
      fundo, ex.: calça bege em fundo claro; era isso que "sumia parte da calça");
    - tira só o véu quase invisível do fundo e as ilhas minúsculas soltas, que viravam sombra estranha.
    Não erode a borda (antes a borda era comida 1 px e o desfoque deixava o produto mole)."""
    from PIL import Image
    import numpy as np
    arr = np.array(im.convert("RGBA"))
    alfa = arr[:, :, 3].astype(np.float32)
    try:
        from scipy import ndimage
    except ImportError:
        alfa[alfa < 10] = 0
        arr[:, :, 3] = alfa.astype(np.uint8)
        return Image.fromarray(arr, "RGBA")
    presente = alfa > 40
    rot, n = ndimage.label(presente)
    if n:
        areas = ndimage.sum(presente, rot, range(1, n + 1))
        grande = max(areas)
        manter = [i + 1 for i, ar in enumerate(areas) if ar >= grande * 0.004]
        corpo = np.isin(rot, manter)
        # furos fechados dentro do objeto (até 3% da área dele) ficam opacos
        cheio = ndimage.binary_fill_holes(corpo)
        furos, nf = ndimage.label(cheio & ~corpo)
        if nf:
            af = ndimage.sum(np.ones_like(alfa), furos, range(1, nf + 1))
            pequenos = [i + 1 for i, ar in enumerate(af) if ar <= corpo.sum() * 0.03]
            alfa[np.isin(furos, pequenos)] = 255
        # dentro do corpo, o que o modelo deixou "meio transparente" e não encosta na borda externa do
        # objeto (está cercado de produto) volta a ser opaco
        meio = corpo & (alfa <= 200)
        borda = cheio & ~ndimage.binary_erosion(cheio, iterations=2)
        partes, nm = ndimage.label(meio)
        if nm:
            na_borda = set(np.unique(partes[borda & meio]).tolist())
            internas = [i for i in range(1, nm + 1) if i not in na_borda]
            alfa[np.isin(partes, internas)] = 255
        # longe do objeto: véu e restos somem
        longe = ~ndimage.binary_dilation(corpo, iterations=3)
        alfa[longe] = 0
    alfa[alfa < 10] = 0
    arr[:, :, 3] = np.clip(alfa, 0, 255).astype(np.uint8)
    return Image.fromarray(arr, "RGBA")


def _conferencia_recorte(original, recorte, saida):
    """Imagem para o agente olhar: original | recorte no escuro | recorte no magenta.
    No magenta aparece na hora qualquer pedaço faltando ou fundo sobrando."""
    from PIL import Image
    h = 700
    def ajusta(im):
        return im.resize((max(1, round(im.width * h / im.height)), h), Image.LANCZOS)
    o = ajusta(original.convert("RGB"))
    r = ajusta(recorte)
    painel = Image.new("RGB", (o.width + r.width * 2 + 40, h + 20), (255, 255, 255))
    painel.paste(o, (10, 10))
    for i, cor in enumerate(((24, 24, 24), (255, 0, 200))):
        fundo = Image.new("RGB", r.size, cor)
        fundo.paste(r, (0, 0), r)
        painel.paste(fundo, (o.width + 20 + i * (r.width + 10), 10))
    painel.save(saida, quality=88)


def recortar(a) -> None:
    """Tira o fundo da foto (produto, pessoa) e devolve PNG transparente, sem bordas sobrando."""
    from PIL import Image
    new_session, remove = _rembg()
    im = Image.open(a.imagem).convert("RGBA")
    sessao = None
    for modelo in dict.fromkeys([a.modelo, "birefnet-general", "isnet-general-use", "u2net"]):
        try:
            sessao = new_session(modelo)
            break
        except Exception:  # noqa: BLE001
            continue
    out = remove(im, session=sessao, alpha_matting=a.refinar, post_process_mask=True)
    out = limpar_recorte(out)
    caixa = out.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
    if caixa:
        out = out.crop(caixa)
    saida = Path(a.saida).with_suffix(".png")
    saida.parent.mkdir(parents=True, exist_ok=True)
    out.save(saida, optimize=True)
    conf = saida.with_name(saida.stem + "_conferir.jpg")
    _conferencia_recorte(im.crop(caixa) if caixa else im, out, conf)
    aviso = ""
    if min(out.size) < 700:
        aviso = (f"\nAVISO: recorte pequeno ({out.width}x{out.height}); numa peça grande vai ficar borrado. "
                 "Procure uma foto maior do produto.")
    print(f"OK {saida} ({out.width}x{out.height}, fundo transparente, modelo {modelo})\n"
          f"CONFIRA {conf}: original | escuro | magenta. Se faltar pedaço do produto ou sobrar fundo, "
          "refaça com outra foto ou outro modelo antes de usar." + aviso)


ESTILOS = {
    # contraste, saturação, brilho, (r, g, b) multiplicadores
    "vivo": (1.12, 1.18, 1.02, (1.0, 1.0, 1.0)),
    "quente": (1.08, 1.06, 1.03, (1.06, 1.0, 0.92)),
    "frio": (1.08, 1.0, 1.0, (0.94, 1.0, 1.07)),
    "pb": (1.18, 0.0, 1.0, (1.0, 1.0, 1.0)),
    "cinema": (1.15, 0.9, 0.97, (1.03, 0.99, 0.95)),
    "suave": (0.94, 0.92, 1.05, (1.02, 1.0, 0.99)),
}


def tratar(a) -> None:
    """Tratamento de cor coerente para uma série inteira (use o mesmo estilo em todas)."""
    from PIL import Image, ImageEnhance, ImageFilter
    c, s, b, (mr, mg, mb) = ESTILOS[a.estilo]
    im = Image.open(a.imagem).convert("RGB")
    im = ImageEnhance.Contrast(im).enhance(c)
    im = ImageEnhance.Color(im).enhance(s)
    im = ImageEnhance.Brightness(im).enhance(b)
    if (mr, mg, mb) != (1.0, 1.0, 1.0):
        r, g, bl = im.split()
        im = Image.merge("RGB", (r.point(lambda v: min(255, int(v * mr))), g.point(lambda v: min(255, int(v * mg))),
                                 bl.point(lambda v: min(255, int(v * mb)))))
    if a.estilo == "cinema":                     # sombras levemente azuladas, luzes quentes
        r, g, bl = im.split()
        bl = bl.point(lambda v: min(255, int(v + (18 * (1 - v / 255)))))
        im = Image.merge("RGB", (r, g, bl))
    im = im.filter(ImageFilter.UnsharpMask(radius=1.6, percent=int(a.nitidez * 100), threshold=3))
    if a.vinheta > 0:
        from PIL import ImageDraw
        w, h = im.size
        mascara = Image.new("L", (w, h), 0)
        ImageDraw.Draw(mascara).ellipse((-w * 0.25, -h * 0.25, w * 1.25, h * 1.25), fill=255)
        mascara = mascara.filter(ImageFilter.GaussianBlur(min(w, h) * 0.18))
        escuro = ImageEnhance.Brightness(im).enhance(1 - a.vinheta)
        im = Image.composite(im, escuro, mascara)
    if a.granulado > 0:
        w, h = im.size
        ruido = Image.effect_noise((w, h), 64).convert("RGB")
        im = Image.blend(im, ruido, a.granulado)
    saida = Path(a.saida)
    saida.parent.mkdir(parents=True, exist_ok=True)
    im.save(saida, quality=94) if saida.suffix.lower() in (".jpg", ".jpeg") else im.save(saida)
    print(f"OK {saida} (estilo {a.estilo})")


def _slug(t: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", t.lower())[:40].strip("-") or "ref"


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("referencias"); s.add_argument("tema", nargs="+"); s.add_argument("--pasta", default="fontes/referencias")
    s.add_argument("--video", action="store_true"); s.add_argument("--fontes", default=""); s.set_defaults(f=referencias)
    s = sub.add_parser("ver-site"); s.add_argument("url"); s.add_argument("saida")
    s.add_argument("--largura", type=int, default=1440); s.add_argument("--altura", type=int, default=2200)
    s.set_defaults(f=ver_site)
    s = sub.add_parser("baixar"); s.add_argument("pasta"); s.add_argument("urls", nargs="+"); s.set_defaults(f=baixar)
    s = sub.add_parser("prancha"); s.add_argument("saida"); s.add_argument("imagens", nargs="+")
    s.add_argument("--colunas", type=int, default=3); s.add_argument("--largura", type=int, default=1500)
    s.add_argument("--legendas", action="store_true"); s.set_defaults(f=prancha)
    s = sub.add_parser("contato"); s.add_argument("video"); s.add_argument("saida")
    s.add_argument("--quadros", type=int, default=12); s.set_defaults(f=contato)
    s = sub.add_parser("recortar"); s.add_argument("imagem"); s.add_argument("saida")
    s.add_argument("--modelo", default="birefnet-general"); s.add_argument("--refinar", action="store_true")
    s.set_defaults(f=recortar)
    s = sub.add_parser("tratar"); s.add_argument("imagem"); s.add_argument("saida")
    s.add_argument("--estilo", choices=sorted(ESTILOS), default="vivo"); s.add_argument("--nitidez", type=float, default=0.6)
    s.add_argument("--vinheta", type=float, default=0.0); s.add_argument("--granulado", type=float, default=0.0)
    s.set_defaults(f=tratar)
    a = ap.parse_args(argv)
    a.f(a)


if __name__ == "__main__":
    main()

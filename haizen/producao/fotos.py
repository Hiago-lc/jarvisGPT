"""De onde vêm as fotos de uma peça de produto: acervo do cliente, site da loja e fotos profissionais na internet.

- ACERVO: as fotos da pasta do cliente viram folhas numeradas que o agente consegue VER. As do iPhone (HEIC)
  são convertidas: antes ele listava o arquivo e não conseguia abrir.
- SITE: a loja diz qual é o produto certo (nome, preço, fotos). Shopify publica o catálogo; nas outras, busca.
- INTERNET: fotos profissionais do MESMO produto (pelo nome exato), com a página de origem anotada. Foto de
  terceiros tem dono: a origem vai no relatório para o dono decidir se usa no anúncio.
"""
from __future__ import annotations

import hashlib
import html
import ipaddress
import json
import os
import re
import time
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

IMAGENS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif"}
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/142.0 Safari/537.36"
# Pastas de peças prontas, fontes e vídeos: não são foto para usar.
_PECAS = re.compile(r"banner|criativo|stories|carross|popup|tabela|id visual|identidade|logo|fontes?$|capa|post|v[ií]deo|motion|legenda|quadros|referencia|"
                    r"atlas|jarvis|_to_delete|mockup|cta\b", re.I)
_SEM_USO = re.compile(r"shutterstock|gettyimages|istockphoto|alamy|dreamstime|depositphotos|123rf|adobestock|stock\.adobe|freepik|vecteezy|pinterest|pinimg|"
                      r"facebook|instagram|tiktok|youtube|ytimg|enjoei|olx\.|aliexpress|shopee|wallapop|ebay|vinted|poshmark|grailed", re.I)
MAX_ACERVO, POR_FOLHA = 160, 24


def _dados() -> Path:
    from core.data_paths import data_dir
    return Path(data_dir())


def _plano(t: str) -> str:
    return unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().lower()


def _abrir(f: Path):
    from PIL import Image, ImageOps
    if f.suffix.lower() in (".heic", ".heif"):
        import pillow_heif
        pillow_heif.register_heif_opener()
    im = Image.open(f)
    if f.suffix.lower() in (".jpg", ".jpeg"):
        im.draft("RGB", (3000, 3000))
    return ImageOps.exif_transpose(im)


# ── acervo do cliente ───────────────────────────────────────────────────────
def _candidatas(marca: Path) -> list[Path]:
    out = []
    for raiz, dirs, arqs in os.walk(marca):
        rel = Path(raiz).relative_to(marca)
        dirs[:] = sorted((d for d in dirs if not d.startswith(".") and not _PECAS.search(_plano(d)) or (len(rel.parts) == 0 and re.search(r"foto|imagen|campanha|produto", _plano(d)))),
                         reverse=True)                    # numeradas: as mais novas primeiro
        if ".trabalho" in arqs or len(rel.parts) >= 4:
            dirs[:] = []
            if ".trabalho" in arqs:                       # entrega do próprio Atlas
                continue
        if rel.parts and _PECAS.search(_plano(rel.parts[-1])) and not re.search(r"foto|imagen|produto|imgs", _plano(rel.parts[-1])):
            continue
        for a in arqs:
            f = Path(raiz) / a
            if f.suffix.lower() in IMAGENS and not _PECAS.search(_plano(f.stem)):
                out.append(f)
    # foto de verdade costuma ser JPG/HEIC; PNG pode ser arte exportada
    return sorted(out, key=lambda f: f.suffix.lower() == ".png")[:MAX_ACERVO]


def pasta_do_acervo(marca: Path) -> Path:
    return _dados() / "acervo" / hashlib.sha1(str(Path(marca)).encode()).hexdigest()[:14]


def acervo(marca: Path, segundos: int = 240) -> dict:
    """{"folhas": [jpg...], "fotos": [{n, arquivo, original, tamanho}]}. Guardado: só refaz se a pasta mudou."""
    marca = Path(marca)
    destino = pasta_do_acervo(marca)
    destino.mkdir(parents=True, exist_ok=True)
    cands = _candidatas(marca)
    assin = hashlib.sha1("|".join(f"{f}{f.stat().st_mtime_ns}" for f in cands).encode()).hexdigest()
    guardado = destino / "acervo.json"
    try:
        g = json.loads(guardado.read_text(encoding="utf-8"))
        if g["assinatura"] == assin and all(Path(x).is_file() for x in g["folhas"]):
            return g
    except (OSError, ValueError, KeyError):
        pass
    fotos, vistos, fim = [], set(), time.time() + segundos
    for f in cands:
        if time.time() > fim:
            break
        try:
            jpg = destino / f"{hashlib.sha1(str(f).encode()).hexdigest()[:12]}{'.png' if f.suffix.lower() == '.png' else '.jpg'}"
            im = _abrir(f)
            if min(im.size) < 700:
                continue
            mini = im.convert("RGB").resize((12, 12))
            cod = hashlib.md5(bytes(v // 24 for v in mini.tobytes())).hexdigest()
            if cod in vistos:
                continue
            vistos.add(cod)
            usar = f
            if f.suffix.lower() in (".heic", ".heif"):
                if not jpg.is_file():
                    im.convert("RGB").save(jpg, quality=95, subsampling=0)
                usar = jpg
            fotos.append({"arquivo": str(usar), "original": f.relative_to(marca).as_posix(), "tamanho": f"{im.width}x{im.height}"})
        except Exception:  # noqa: BLE001 - uma foto ruim não perde as outras
            continue
    for i, x in enumerate(fotos, 1):
        x["n"] = i
    folhas = [_folha(fotos[i:i + POR_FOLHA], destino / f"acervo-{i // POR_FOLHA + 1}.jpg") for i in range(0, len(fotos), POR_FOLHA)]
    g = {"assinatura": assin if time.time() <= fim else "", "folhas": [str(x) for x in folhas], "fotos": fotos}
    guardado.write_text(json.dumps(g, ensure_ascii=False), encoding="utf-8")
    return g


def _folha(fotos: list[dict], saida: Path, col: int = 6) -> Path:
    from PIL import Image, ImageDraw, ImageFont
    w, hh = 300, 372
    try:
        fonte = ImageFont.load_default(30)
    except TypeError:
        fonte = ImageFont.load_default()
    c = Image.new("RGB", (col * w, -(-len(fotos) // col) * hh), "#EDEDED")
    d = ImageDraw.Draw(c)
    for i, x in enumerate(fotos):
        try:
            im = _abrir(Path(x["arquivo"])).convert("RGBA")
        except Exception:  # noqa: BLE001
            continue
        im.thumbnail((w - 10, hh - 10))
        px, py = i % col * w + (w - im.width) // 2, i // col * hh + 5
        c.paste(im, (px, py), im)
        d.rectangle((i % col * w + 5, py, i % col * w + 62, py + 40), fill="#17130F")
        d.text((i % col * w + 12, py + 3), str(x["n"]), fill="white", font=fonte)
    c.save(saida, quality=86)
    return saida


# ── site da loja ────────────────────────────────────────────────────────────
def site_limpo(site: str) -> str:
    """https://dominio, só endereço público."""
    s = (site or "").strip()
    p = urllib.parse.urlparse(s if "://" in s else "https://" + s)
    host = (p.hostname or "").lower()
    try:
        interno = not ipaddress.ip_address(host).is_global
    except ValueError:
        interno = "." not in host or host.endswith((".local", ".internal", ".localhost"))
    if p.scheme not in ("http", "https") or not host or interno or p.username:
        raise ValueError("diga o site da loja (ex.: sualoja.com.br)")
    return f"https://{host}"


def _http(url: str, limite: int = 25_000_000) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "pt-BR,pt;q=0.9"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.read(limite)


def catalogo(site: str) -> list[dict]:
    """Produtos de uma loja Shopify: [{nome, preco, de, link, fotos}]. Vazio = não é Shopify (ou não publica)."""
    site = site_limpo(site)
    arq = _dados() / "acervo" / f"loja-{re.sub(r'[^a-z0-9]+', '-', site[8:])}.json"
    try:
        if time.time() - arq.stat().st_mtime < 12 * 3600:
            return json.loads(arq.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    out = []
    for pag in range(1, 13):
        try:
            ps = json.loads(_http(f"{site}/products.json?limit=250&page={pag}")).get("products") or []
        except Exception:  # noqa: BLE001
            break
        for p in ps:
            v = next((x for x in p.get("variants") or [] if x.get("available")), (p.get("variants") or [{}])[0])
            out.append({"nome": p.get("title"), "preco": v.get("price"), "de": v.get("compare_at_price"), "disponivel": any(x.get("available") for x in p.get("variants") or []),
                        "link": f"{site}/products/{p.get('handle')}", "marca": p.get("vendor"), "fotos": [i["src"] for i in p.get("images") or [] if i.get("src")]})
        if len(ps) < 250:
            break
    if out:
        arq.parent.mkdir(parents=True, exist_ok=True)
        arq.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out


def procurar_no_site(site: str, termo: str, n: int = 4) -> list[dict]:
    chaves = [p for p in re.findall(r"[a-z0-9]+", _plano(termo)) if len(p) > 2 and p not in ("kit", "com", "para", "das", "dos", "por")]

    def pontos(p):
        nome = _plano(p["nome"])
        return sum((k[:-1] if k.endswith("s") and len(k) > 4 else k) in nome for k in chaves)
    achados = sorted((p for p in catalogo(site) if pontos(p)), key=lambda p: (-pontos(p), not p["disponivel"], -len(p["fotos"])))
    topo = pontos(achados[0]) if achados else 0
    return [p for p in achados if pontos(p) >= max(1, topo - 1)][:n]


# ── internet ────────────────────────────────────────────────────────────────
def _bing(consulta: str) -> list[dict]:
    q = urllib.parse.urlencode({"q": consulta, "first": 0, "count": 60, "mmasync": 1, "qft": "+filterui:imagesize-large"})
    pag = _http(f"https://www.bing.com/images/async?{q}").decode("utf-8", "replace")
    out = []
    for bloco in re.findall(r'\bm="(\{[^"]*?\})"', pag):
        try:
            d = json.loads(html.unescape(bloco))
        except ValueError:
            continue
        if str(d.get("murl", "")).startswith("http"):
            out.append({"foto": d["murl"], "link": d.get("purl") or "", "titulo": (d.get("t") or "")[:110]})
    return out


def procurar_na_internet(termo: str, n: int = 8) -> list[dict]:
    """Fotos profissionais (com modelo ou estúdio) do produto, sem bancos com marca d'água nem anúncio de usado."""
    out, vistos = [], set()
    for consulta in (f"{termo} model wearing", f"{termo} modelo", termo):
        try:
            achadas = _bing(consulta)
        except Exception:  # noqa: BLE001
            continue
        for x in achadas:
            if x["foto"] not in vistos and not _SEM_USO.search(x["foto"] + " " + x["link"]):
                vistos.add(x["foto"])
                out.append(x)
        if len(out) >= n * 4:
            break
    return out[:n * 4]


def _baixar(url: str, alvo: Path, minimo: int) -> str:
    """Salva como JPG/PNG se for imagem de verdade e grande o bastante. Devolve o tamanho ("" = não serve)."""
    import io
    from PIL import Image
    host = (urllib.parse.urlparse(url).hostname or "")
    try:
        site_limpo(host)
        im = Image.open(io.BytesIO(_http(url)))
        if min(im.size) < minimo:
            return ""
        im.convert("RGB").save(alvo, quality=95, subsampling=0)
        return f"{im.width}x{im.height}"
    except Exception:  # noqa: BLE001
        return ""


def do_produto(produto: str, pasta: Path, site: str = "", internet: bool = True, quantidade: int = 6, busca: str = "") -> dict:
    """Junta as fotos do produto em fontes/produto, com folha numerada e a origem de cada uma."""
    destino = Path(pasta) / "fontes" / "produto"
    destino.mkdir(parents=True, exist_ok=True)
    itens, no_site, avisos = [], [], []
    curto = re.sub(r"[^a-z0-9]+", "-", _plano(produto)).strip("-")[:28].strip("-") or "produto"      # um produto não apaga a foto do outro
    if site:
        try:
            no_site = procurar_no_site(site, produto)
            if not no_site:
                dom = site_limpo(site)[8:]
                fotos = [x for x in _bing(f"site:{dom} {produto}") if dom.removeprefix("www.") in x["link"]][:4]
                no_site = [{"nome": x["titulo"], "preco": None, "de": None, "link": x["link"], "fotos": [x["foto"]]} for x in fotos]
        except Exception as e:  # noqa: BLE001
            avisos.append(f"site da loja: {str(e)[:120]}")
        for p in no_site:
            for u in p["fotos"][:3]:
                alvo = destino / f"site-{curto}-{len(itens) + 1:02d}.jpg"
                tam = _baixar(u, alvo, 600)
                if tam:
                    itens.append({"arquivo": str(alvo), "origem": "site do cliente", "link": p["link"], "titulo": p["nome"], "tamanho": tam})
    if internet:
        base = busca.strip() or (no_site[0]["nome"] if no_site and no_site[0].get("nome") else produto)
        q = 0
        achadas = procurar_na_internet(base, quantidade)
        for x in achadas:
            alvo = destino / f"internet-{curto}-{q + 1:02d}.jpg"
            tam = _baixar(x["foto"], alvo, 900)
            if tam:
                q += 1
                itens.append({"arquivo": str(alvo), "origem": "internet", "link": x["link"], "titulo": x["titulo"], "tamanho": tam})
            if q >= quantidade:
                break
        if not q:
            avisos.append(f"a internet não devolveu foto grande desse produto (busca: {base}; {len(achadas)} resultado(s)). Tente outra `busca`, em inglês e mais curta")
    for i, x in enumerate(itens, 1):
        x["n"] = i
    folha = str(_folha(itens, destino / f"folha-{curto}.jpg")) if itens else ""
    antigos = []
    try:
        antigos = json.loads((destino / "origem.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    novos = {x["arquivo"] for x in itens}
    (destino / "origem.json").write_text(json.dumps([x for x in antigos if x["arquivo"] not in novos] + itens, ensure_ascii=False, indent=1), encoding="utf-8")
    with (destino / "buscas.txt").open("a", encoding="utf-8") as fh:      # para saber depois o que cada busca trouxe
        fh.write(f"{time.strftime('%d/%m %H:%M')} | {produto} | site: {site or '-'} {len(no_site)} produto(s) | internet: "
                 f"{sum(x['origem'] == 'internet' for x in itens)} foto(s) | {'; '.join(avisos) or 'ok'}\n")
    return {"produtos": [{k: p.get(k) for k in ("nome", "preco", "de", "link")} for p in no_site], "fotos": itens, "folha": folha, "avisos": avisos}


def usadas_da_internet(pasta: Path) -> list[dict]:
    """As fotos de terceiros que entraram nas peças (o nome do arquivo ou do recorte aparece no HTML)."""
    fontes = Path(pasta) / "fontes"
    try:
        orig = [x for x in json.loads((fontes / "produto" / "origem.json").read_text(encoding="utf-8")) if x["origem"] == "internet"]
    except (OSError, ValueError):
        return []
    textos = " ".join(f.read_text(encoding="utf-8", errors="replace") for f in fontes.glob("*.html"))
    return [x for x in orig if Path(x["arquivo"]).stem in textos]

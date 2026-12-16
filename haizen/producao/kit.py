"""Kit da marca: o sistema lê a pasta do cliente e junta, num lugar só, o que todo agente precisa
para a peça parecer da marca: logos (os melhores arquivos), cores (tiradas dos logos), fontes
(os arquivos .ttf/.otf da pasta), o manual (PDF), e as peças já aprovadas.

Sai uma prancha (kit-da-marca.jpg) e um texto (kit-da-marca.md) com os caminhos. Fica guardado no
servidor (não suja o Drive) e é refeito quando a pasta muda ou a cada 7 dias. Na hora do trabalho,
uma cópia vai para fontes/ da pasta do trabalho e o CLAUDE.md manda o agente abrir.
Nada da pasta do cliente é alterado: só lemos.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from haizen import store

IMAGENS = {".png", ".svg", ".jpg", ".jpeg", ".webp"}
FONTES = {".ttf", ".otf"}
MAX_ARQUIVOS = 5000
VALIDADE = 7 * 86400
_PALAVRAS_LOGO = ("logo", "logotipo", "marca", "simbolo", "símbolo", "assinatura", "brand")
_PALAVRAS_MANUAL = ("manual", "brandbook", "brand book", "identidade", "guia", "guideline")


def _pasta_kits() -> Path:
    p = store.caminho_banco().parent / "kits"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _slug(t: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (t or "").lower()).strip("-")[:60] or "cliente"


def _varrer(marca: Path) -> list[Path]:
    achados: list[Path] = []
    for raiz, dirs, arqs in os.walk(marca):
        rel = Path(raiz).relative_to(marca)
        dirs[:] = [d for d in dirs if not d.startswith(".") and "jarvis" not in d.lower() and "atlas" not in d.lower()
                   and d not in {"node_modules", "__pycache__", "vendor"}]
        if len(rel.parts) >= 4:
            dirs[:] = []
        for a in arqs:
            achados.append(Path(raiz) / a)
            if len(achados) >= MAX_ARQUIVOS:
                return achados
    return achados


def _e_logo(f: Path, marca: Path) -> int:
    """Pontos de 'cara de logo' (0 = não é)."""
    if f.suffix.lower() not in IMAGENS:
        return 0
    partes = [p.lower() for p in f.relative_to(marca).parts]
    nome = partes[-1]
    pts = 0
    if any(k in nome for k in _PALAVRAS_LOGO):
        pts += 4
    if any(any(k in p for k in _PALAVRAS_LOGO) for p in partes[:-1]):
        pts += 3
    if not pts:
        return 0
    pts += {".svg": 3, ".png": 2}.get(f.suffix.lower(), 0)
    if any(k in nome for k in ("mockup", "post", "story", "feed", "banner")):
        pts -= 3
    return max(0, pts)


def _raster(f: Path, tmp: Path, largura: int = 600) -> Path | None:
    if f.suffix.lower() != ".svg":
        return f
    if not shutil.which("rsvg-convert"):
        return None
    out = tmp / (hashlib.sha1(str(f).encode()).hexdigest()[:10] + ".png")
    r = subprocess.run(["rsvg-convert", "-w", str(largura), str(f), "-o", str(out)], capture_output=True, timeout=30,
                       stdin=subprocess.DEVNULL)
    return out if r.returncode == 0 and out.is_file() else None


def _paleta(imagens: list[Path], n: int = 6) -> list[str]:
    from PIL import Image
    pixels = []
    for f in imagens[:3]:
        try:
            with Image.open(f) as im:
                im = im.convert("RGBA")
                im.thumbnail((200, 200))
                pixels += [p[:3] for p in im.getdata() if p[3] > 200]
        except Exception:  # noqa: BLE001
            continue
    if not pixels:
        return []
    base = Image.new("RGB", (len(pixels), 1))
    base.putdata(pixels)
    pal = base.quantize(colors=n + 4, method=Image.Quantize.MEDIANCUT)
    paleta = pal.getpalette()
    out: list[tuple[int, int, int]] = []
    for _c, i in sorted(pal.getcolors(), reverse=True):
        cor = tuple(paleta[i * 3:i * 3 + 3])
        if all(sum(abs(a - b) for a, b in zip(cor, o)) > 60 for o in out):
            out.append(cor)
        if len(out) >= n:
            break
    return [f"#{r:02X}{g:02X}{b:02X}" for r, g, b in out]


def _nome_fonte(f: Path) -> str:
    try:
        from PIL import ImageFont
        fam, estilo = ImageFont.truetype(str(f), 20).getname()
        return f"{fam} {estilo}".strip()
    except Exception:  # noqa: BLE001
        return f.stem


def _assinatura(marca: Path, arquivos: list[Path]) -> str:
    h = hashlib.sha1()
    for f in sorted(arquivos):
        if f.suffix.lower() in IMAGENS | FONTES | {".pdf"}:
            try:
                h.update(f"{f}|{f.stat().st_mtime_ns}".encode())
            except OSError:
                pass
    return h.hexdigest()


def montar(marca: Path, cliente: str = "", forcar: bool = False) -> dict:
    """Monta (ou reaproveita) o kit. Devolve {pasta, md, jpg, logos, cores, fontes, manual, pecas}."""
    marca = Path(marca)
    destino = _pasta_kits() / _slug(cliente or marca.name)
    destino.mkdir(parents=True, exist_ok=True)
    meta_arq = destino / "kit.json"
    arquivos = _varrer(marca)
    assin = _assinatura(marca, arquivos)
    try:
        meta = json.loads(meta_arq.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        meta = {}
    if (not forcar and meta.get("assinatura") == assin and time.time() - meta.get("feito_em", 0) < VALIDADE
            and (destino / "kit-da-marca.jpg").is_file()):
        return meta

    logos = sorted((f for f in arquivos if _e_logo(f, marca)), key=lambda f: (-_e_logo(f, marca), len(str(f))))[:6]
    fontes = [f for f in arquivos if f.suffix.lower() in FONTES][:6]
    manuais = [f for f in arquivos if f.suffix.lower() == ".pdf" and any(k in f.name.lower() for k in _PALAVRAS_MANUAL)][:2]
    pecas: list[Path] = []
    try:
        from haizen import executor
        for d in executor.aprovados_do_cliente(cliente or marca.name):
            pecas += sorted(x for x in d.iterdir() if x.suffix.lower() in {".png", ".jpg", ".jpeg"})[:2]
    except Exception:  # noqa: BLE001
        pass
    if len(pecas) < 6:          # completa com as peças mais recentes da pasta (não logos)
        recentes = sorted((f for f in arquivos if f.suffix.lower() in {".png", ".jpg", ".jpeg"} and f not in logos
                           and f.stat().st_size > 30_000), key=lambda f: f.stat().st_mtime, reverse=True)
        pecas += recentes[:6 - len(pecas)]
    with tempfile.TemporaryDirectory() as tmp:
        rasters = [r for r in (_raster(f, Path(tmp)) for f in logos) if r]
        cores = _paleta(rasters)
        _prancha(destino / "kit-da-marca.jpg", cliente or marca.name, rasters, cores, fontes, pecas)
    meta = {"assinatura": assin, "feito_em": time.time(), "marca": str(marca), "cliente": cliente,
            "logos": [str(f) for f in logos], "cores": cores, "fontes": [{"arquivo": str(f), "nome": _nome_fonte(f)} for f in fontes],
            "manual": [str(f) for f in manuais], "pecas": [str(f) for f in pecas[:8]],
            "jpg": str(destino / "kit-da-marca.jpg"), "md": str(destino / "kit-da-marca.md")}
    (destino / "kit-da-marca.md").write_text(texto(meta), encoding="utf-8")
    meta_arq.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return meta


def texto(meta: dict) -> str:
    l = [f"# Kit da marca: {meta.get('cliente') or Path(meta['marca']).name}",
         "Montado automaticamente a partir da pasta do cliente. USE estes arquivos: não recrie logo, não invente cor.",
         "", "## Logos (do mais indicado para o menos)"]
    l += [f"- `{x}`" for x in meta["logos"]] or ["- (nenhum arquivo com cara de logo na pasta: procure com `inventario`)"]
    l += ["", "## Cores (tiradas dos logos)"]
    l += [f"- {c}" for c in meta["cores"]] or ["- (sem logo para tirar as cores)"]
    l += ["", "## Fontes da marca (arquivos na pasta)"]
    l += [f"- {f['nome']}: `{f['arquivo']}` (carregue com @font-face)" for f in meta["fontes"]] or \
         ["- (nenhum arquivo de fonte: siga o manual ou as peças aprovadas)"]
    if meta["manual"]:
        l += ["", "## Manual da marca"] + [f"- `{x}` (leia as páginas de uso do logo e cores)" for x in meta["manual"]]
    if meta["pecas"]:
        l += ["", "## Peças aprovadas / recentes (o padrão de acabamento)"] + [f"- `{x}`" for x in meta["pecas"]]
    return "\n".join(l) + "\n"


def _prancha(saida: Path, titulo: str, logos: list[Path], cores: list[str], fontes: list[Path], pecas: list[Path]) -> None:
    from PIL import Image, ImageDraw, ImageFont
    L = 1600
    def fonte(tam, negrito=False):
        for f in ("DejaVuSans-Bold.ttf" if negrito else "DejaVuSans.ttf",):
            try:
                return ImageFont.truetype(f, tam)
            except OSError:
                pass
        return ImageFont.load_default()
    blocos = []
    y = 40
    alt = 110 + (260 if logos else 0) + (170 if cores else 0) + (90 * min(4, len(fontes)) + 60 if fontes else 0) + (330 if pecas else 0)
    img = Image.new("RGB", (L, max(400, alt)), "#F3F1E8")
    d = ImageDraw.Draw(img)
    d.text((40, y), f"KIT DA MARCA · {titulo}", fill="#0B1D23", font=fonte(38, True)); y += 70
    if logos:
        d.text((40, y), "LOGOS", fill="#5A6366", font=fonte(20, True)); y += 34
        x = 40
        for i, f in enumerate(logos[:4]):
            fundo = "#FFFFFF" if i % 2 == 0 else "#16323B"
            d.rectangle([x, y, x + 360, y + 200], fill=fundo)
            try:
                with Image.open(f) as im:
                    im = im.convert("RGBA"); im.thumbnail((320, 170))
                    img.paste(im, (x + (360 - im.width) // 2, y + (200 - im.height) // 2), im)
            except Exception:  # noqa: BLE001
                pass
            x += 380
        y += 226
    if cores:
        d.text((40, y), "CORES", fill="#5A6366", font=fonte(20, True)); y += 34
        for i, c in enumerate(cores[:8]):
            x = 40 + i * 190
            d.rectangle([x, y, x + 170, y + 90], fill=c, outline="#C9C4B3")
            d.text((x, y + 98), c, fill="#1D2427", font=fonte(20))
        y += 136
    if fontes:
        d.text((40, y), "FONTES", fill="#5A6366", font=fonte(20, True)); y += 34
        for f in fontes[:4]:
            try:
                ff = ImageFont.truetype(str(f), 46)
                d.text((40, y), f"Aa Bb Cc 123 — {titulo}"[:40], fill="#1D2427", font=ff)
            except Exception:  # noqa: BLE001
                d.text((40, y), f.name, fill="#1D2427", font=fonte(30))
            d.text((1100, y + 14), _nome_fonte(f)[:30], fill="#5A6366", font=fonte(20))
            y += 90
        y += 20
    if pecas:
        d.text((40, y), "PEÇAS APROVADAS / RECENTES", fill="#5A6366", font=fonte(20, True)); y += 34
        x = 40
        for f in pecas[:6]:
            try:
                with Image.open(f) as im:
                    im = im.convert("RGB"); im.thumbnail((240, 270))
                    img.paste(im, (x, y))
                    x += im.width + 16
            except Exception:  # noqa: BLE001
                continue
            if x > L - 250:
                break
    img.save(saida, quality=88)


def copiar_para(pasta: Path, meta: dict) -> list[Path]:
    """Cópia do kit para fontes/ da pasta do trabalho (o agente lê de lá)."""
    feitos = []
    alvo = pasta / "fontes"
    alvo.mkdir(parents=True, exist_ok=True)
    for chave, nome in (("jpg", "kit-da-marca.jpg"), ("md", "kit-da-marca.md")):
        src = Path(meta.get(chave) or "")
        if src.is_file():
            shutil.copy2(src, alvo / nome)
            feitos.append(alvo / nome)
    return feitos

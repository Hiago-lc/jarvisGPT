"""Baixa vídeos (e fotos) de links que vêm no pedido: Instagram, YouTube, TikTok etc.

Instagram: primeiro pela API oficial da Meta, com o token da agência (funciona do servidor, onde o
Instagram bloqueia downloads "anônimos"):
  1. posts das contas do Instagram ligadas ao token (a do cliente, se estiver conectada);
  2. se o pedido disser o @ do perfil, os posts públicos dessa conta profissional (business discovery).
Depois, para qualquer site, o yt-dlp (instalado no primeiro uso).
"""
from __future__ import annotations

import re
import subprocess
import sys
import urllib.request
from pathlib import Path

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
_CODIGO = re.compile(r"instagram\.com/(?:[\w.]+/)?(?:reels?|p|tv)/([\w-]+)", re.I)


def codigo_instagram(url: str) -> str:
    m = _CODIGO.search(url or "")
    return m.group(1) if m else ""


def _baixar_arquivo(url: str, destino: Path) -> Path:
    destino.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=180) as r, open(destino, "wb") as f:
        while bloco := r.read(1 << 20):
            f.write(bloco)
    return destino


def _midias_do_post(post: dict, ig) -> list[tuple[str, str]]:
    """[(tipo, url)] de um post: vídeo, foto ou os itens de um carrossel."""
    if post.get("media_type") == "CAROUSEL_ALBUM":
        try:
            filhos = ig._get(f"{post['id']}/children", fields="media_type,media_url,thumbnail_url").get("data") or []
        except Exception:  # noqa: BLE001
            filhos = []
        return [(f.get("media_type", ""), f.get("media_url") or f.get("thumbnail_url") or "") for f in filhos
                if f.get("media_url") or f.get("thumbnail_url")]
    url = post.get("media_url") or post.get("thumbnail_url") or ""
    return [(post.get("media_type", ""), url)] if url else []


def _posts_paginados(ig, ig_id: str, maximo: int = 300) -> list[dict]:
    out, apos = [], ""
    while len(out) < maximo:
        params = {"limit": 50, "fields": "id,media_type,media_url,thumbnail_url,permalink"}
        if apos:
            params["after"] = apos
        r = ig._get(f"{ig_id}/media", **params)
        out += r.get("data") or []
        apos = ((r.get("paging") or {}).get("cursors") or {}).get("after", "")
        if not apos or not (r.get("paging") or {}).get("next"):
            break
    return out


def _pela_meta(codigo: str, perfil: str) -> tuple[dict | None, str]:
    """(post, de onde veio) achado pela API da Meta, ou (None, motivo)."""
    try:
        from haizen.social import instagram as ig
        contas = ig.contas()
    except Exception as e:  # noqa: BLE001
        return None, f"Meta indisponível ({e})"
    if not contas:
        return None, "nenhuma conta do Instagram ligada ao token da Meta"
    for c in contas:
        try:
            for p in _posts_paginados(ig, c["ig_id"]):
                if codigo in (p.get("permalink") or ""):
                    p["_ig"] = ig
                    return p, f"@{c.get('username')}"
        except Exception:  # noqa: BLE001
            continue
    if perfil:
        try:
            dados = ig.outro_perfil(contas[0]["ig_id"], perfil, limite=100)
            for p in dados.get("posts") or []:
                if codigo in (p.get("permalink") or ""):
                    p["_ig"] = ig
                    return p, f"@{dados.get('username')} (perfil público)"
            return None, f"o post não está entre os 100 mais recentes de @{perfil.lstrip('@')}"
        except Exception as e:  # noqa: BLE001
            return None, f"não consegui ver @{perfil.lstrip('@')} ({e})"
    return None, "o post não é de uma conta ligada à agência (diga o @ do perfil para eu procurar)"


def _yt_dlp():
    try:
        import yt_dlp
        return yt_dlp
    except ImportError:
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "yt-dlp"], check=False,
                       stdin=subprocess.DEVNULL, capture_output=True)
        import yt_dlp
        return yt_dlp


def _pelo_yt_dlp(url: str, pasta: Path, nome: str) -> list[Path]:
    yd = _yt_dlp()
    opcoes = {"outtmpl": str(pasta / f"{nome}.%(ext)s"), "quiet": True, "no_warnings": True, "noplaylist": False,
              "format": "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b", "merge_output_format": "mp4",
              "playlist_items": "1-10", "http_headers": {"User-Agent": UA}}
    try:
        from haizen.producao.ferramentas import ffmpeg
        opcoes["ffmpeg_location"] = ffmpeg()
    except Exception:  # noqa: BLE001
        pass
    antes = set(pasta.glob(f"{nome}*"))
    with yd.YoutubeDL(opcoes) as y:
        y.download([url])
    return sorted(set(pasta.glob(f"{nome}*")) - antes)


def baixar_video(url: str, pasta: Path, perfil: str = "") -> str:
    pasta.mkdir(parents=True, exist_ok=True)
    codigo = codigo_instagram(url)
    nome = f"ig-{codigo}" if codigo else "video-" + re.sub(r"[^\w]+", "-", url.split("//")[-1])[:40].strip("-")
    ja = sorted(pasta.glob(f"{nome}*.*"))
    if ja:
        return "OK (já baixado)\n" + "\n".join(str(f) for f in ja)
    avisos = []
    if codigo:
        post, origem = _pela_meta(codigo, perfil)
        if post:
            ig = post.pop("_ig")
            arquivos = []
            for i, (tipo, u) in enumerate(_midias_do_post(post, ig), 1):
                ext = ".mp4" if tipo == "VIDEO" else ".jpg"
                sufixo = f"-{i:02d}" if post.get("media_type") == "CAROUSEL_ALBUM" else ""
                try:
                    arquivos.append(_baixar_arquivo(u, pasta / f"{nome}{sufixo}{ext}"))
                except Exception as e:  # noqa: BLE001
                    avisos.append(f"item {i}: {e}")
            if arquivos:
                return f"OK pela API da Meta ({origem})\n" + "\n".join(str(f) for f in arquivos)
        avisos.append(origem)
    try:
        arquivos = _pelo_yt_dlp(url, pasta, nome)
        if arquivos:
            return "OK\n" + "\n".join(str(f) for f in arquivos)
        avisos.append("o download não trouxe nenhum arquivo")
    except Exception as e:  # noqa: BLE001
        avisos.append(f"download direto falhou: {str(e)[:200]}")
    return ("FALHOU " + url + "\n" + "\n".join(f"- {a}" for a in avisos) +
            "\nPeça ao usuário o arquivo na pasta do cliente no Drive (ou o @ do perfil, se for Instagram).")

"""Link do Google Drive para um arquivo ou pasta do Drive montado no servidor.

No servidor as pastas dos clientes são o Drive montado pelo rclone (HAIZEN_RAIZ_DRIVE). "Abrir pasta"
não tem Explorer para abrir: em vez disso, o navegador abre o mesmo item no drive.google.com.
O ID do item vem do próprio rclone (lsjson --stat), com a configuração que monta o Drive.
"""
from __future__ import annotations

import json
import os
import subprocess
import threading
from pathlib import Path

_CACHE: dict[str, str] = {}
_TRAVA = threading.Lock()


def ativo() -> bool:
    """Há Drive montado pelo servidor (e não um Drive para computador no Windows)."""
    return bool(os.environ.get("HAIZEN_RAIZ_DRIVE")) and os.name != "nt"


def _conf() -> str:
    return os.environ.get("HAIZEN_RCLONE_CONF", "/etc/jarvis/rclone.conf")


def _remoto() -> str:
    return os.environ.get("HAIZEN_RCLONE_REMOTO", "drive:")


def _id(rel: str) -> tuple[str, bool] | None:
    cmd = ["rclone", "--config", _conf(), "lsjson", "--stat", "--no-modtime", "--no-mimetype",
           _remoto() + rel]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=40, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode != 0:
        return None
    try:
        d = json.loads(r.stdout or "{}")
    except ValueError:
        return None
    return (d.get("ID") or "", bool(d.get("IsDir"))) if d.get("ID") else None


def url_do_id(item_id: str, pasta: bool) -> str:
    return (f"https://drive.google.com/drive/folders/{item_id}" if pasta
            else f"https://drive.google.com/file/d/{item_id}/view")


def link(caminho: str | Path) -> str:
    """URL do item no Drive. Se o arquivo acabou de ser gravado e ainda não subiu, devolve a pasta
    dele (ou a mais próxima que já existe no Drive)."""
    raiz = Path(os.environ.get("HAIZEN_RAIZ_DRIVE", "/srv/drive")).resolve()
    p = Path(caminho).resolve()
    if raiz != p and raiz not in p.parents:
        raise ValueError("isso não está no Drive")
    with _TRAVA:
        if str(p) in _CACHE:
            return _CACHE[str(p)]
    alvo = p
    while True:
        rel = "" if alvo == raiz else alvo.relative_to(raiz).as_posix()
        achado = _id(rel) if rel else None
        if achado:
            url = url_do_id(*achado)
            with _TRAVA:
                if alvo == p:
                    _CACHE[str(p)] = url
            return url
        if alvo == raiz or not rel:
            return "https://drive.google.com/drive/my-drive"
        alvo = alvo.parent

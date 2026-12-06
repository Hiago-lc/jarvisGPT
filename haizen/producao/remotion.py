"""Remotion para os vídeos de motion graphics.

Um projeto Remotion tem milhares de arquivos de dependência (node_modules). Isso não pode ir para a
pasta do trabalho (é o Drive) nem ser instalado a cada vídeo. Então:
- `sudo jarvis skills` deixa um projeto-base pronto em ~/remotion/base, com tudo instalado;
- cada vídeo ganha uma cópia leve em ~/remotion/trabalhos/<nome>, com node_modules apontando para o
  da base;
- o MP4 (e os quadros de conferência) são gravados na pasta do trabalho.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

IGNORAR = {"node_modules", "out", ".git", "build", ".cache"}


def raiz() -> Path:
    return Path(os.environ.get("HAIZEN_REMOTION_DIR") or (Path.home() / "remotion"))


def base() -> Path:
    return raiz() / "base"


def trabalhos() -> Path:
    return raiz() / "trabalhos"


def pronto() -> bool:
    return (base() / "package.json").is_file() and (base() / "node_modules" / "remotion").is_dir()


def _nome(nome: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "-", nome).strip("-")[:60] or "video"


def criar_projeto(nome: str) -> Path:
    if not pronto():
        raise RuntimeError("o Remotion não está instalado no servidor (rode: sudo jarvis skills)")
    destino = trabalhos() / _nome(nome)
    if destino.exists():
        return destino
    destino.mkdir(parents=True)
    for item in base().iterdir():
        if item.name in IGNORAR:
            continue
        if item.is_dir():
            shutil.copytree(item, destino / item.name)
        else:
            shutil.copy2(item, destino / item.name)
    try:
        os.symlink(base() / "node_modules", destino / "node_modules", target_is_directory=True)
    except OSError:
        shutil.copytree(base() / "node_modules", destino / "node_modules", symlinks=True)
    return destino


def projeto(caminho: str) -> Path:
    p = Path(caminho).expanduser().resolve()
    if trabalhos().resolve() not in p.parents or not (p / "package.json").is_file():
        raise ValueError("isso não é um projeto Remotion criado com remotion_projeto")
    return p


def _npx(proj: Path, *args: str, timeout: int = 3600) -> str:
    npx = shutil.which("npx") or "npx"
    r = subprocess.run([npx, "remotion", *args], cwd=proj, capture_output=True, text=True, timeout=timeout,
                       stdin=subprocess.DEVNULL, env={**os.environ, "CI": "1"})
    saida = ((r.stdout or "") + "\n" + (r.stderr or "")).strip()
    if r.returncode != 0:
        raise RuntimeError(f"Remotion falhou: {saida[-1500:]}")
    return saida


def composicoes(proj: Path) -> str:
    return _npx(proj, "compositions", "--log=error", timeout=600)


def render(proj: Path, composicao: str, saida: Path, extra: list[str] | None = None) -> Path:
    saida.parent.mkdir(parents=True, exist_ok=True)
    _npx(proj, "render", composicao, str(saida), "--log=error", "--overwrite", *(extra or []))
    return saida


def quadro(proj: Path, composicao: str, frame: int, saida: Path) -> Path:
    saida.parent.mkdir(parents=True, exist_ok=True)
    _npx(proj, "still", composicao, str(saida), f"--frame={int(frame)}", "--log=error", "--overwrite", timeout=600)
    return saida

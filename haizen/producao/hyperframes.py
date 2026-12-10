"""HyperFrames (HeyGen, Apache 2.0) para vídeos de motion: o vídeo é um HTML com GSAP, renderizado
quadro a quadro em MP4. Feito para agentes: tem checagem de layout/contraste, "craft" (trechos mortos,
cenas vazias), fotos do vídeo em instantes exatos e ~450 blocos prontos (transições, tipografia
cinética, 3D, movimentos de câmera).

Como no Remotion, o projeto mora fora do Drive (~/hyperframes/trabalhos/<nome>) e só o MP4 e os
quadros de conferência vão para a pasta do trabalho. O agente usa as ferramentas hyperframes_* (não
roda o CLI direto): assim nada de `share`/`publish`/`cloud` manda material de cliente para fora.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

VERSAO = "0.10.29"
FORMATOS = {"16:9": ("landscape", 1920, 1080), "9:16": ("portrait", 1080, 1920), "1:1": ("square", 1080, 1080),
            "4:5": ("portrait", 1080, 1350)}
MAX_ARQUIVO_COPIA = 400 * 1024 * 1024


def raiz() -> Path:
    return Path(os.environ.get("HAIZEN_HYPERFRAMES_DIR") or (Path.home() / "hyperframes"))


def trabalhos() -> Path:
    return raiz() / "trabalhos"


def binario() -> str | None:
    local = raiz() / "node_modules" / ".bin" / "hyperframes"
    if local.is_file():
        return str(local)
    return shutil.which("hyperframes")


def pronto() -> bool:
    return binario() is not None


def _env() -> dict:
    cfg = raiz() / ".config"
    return {**os.environ, "HYPERFRAMES_NO_TELEMETRY": "1", "DO_NOT_TRACK": "1", "HYPERFRAMES_NO_UPDATE_CHECK": "1",
            "HYPERFRAMES_SKIP_SKILLS": "1", "HYPERFRAMES_CONFIG_DIR": str(cfg), "CI": "1"}


def _nome(nome: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "-", nome).strip("-")[:60] or "video"


def _cli(proj: Path | None, *args: str, timeout: int = 1800, ok_codigos: tuple[int, ...] = (0,)) -> str:
    b = binario()
    if not b:
        raise RuntimeError("o HyperFrames não está instalado no servidor (rode: sudo jarvis skills)")
    r = subprocess.run([b, *args], cwd=str(proj) if proj else None, capture_output=True, text=True,
                       timeout=timeout, stdin=subprocess.DEVNULL, env=_env())
    saida = ((r.stdout or "") + "\n" + (r.stderr or "")).strip()
    if r.returncode not in ok_codigos:
        raise RuntimeError(f"HyperFrames falhou ({' '.join(args[:2])}): {saida[-2000:]}")
    return saida


def criar_projeto(nome: str, formato: str = "16:9", arquivos: list[Path] | None = None) -> Path:
    """Projeto novo (ou o existente com esse nome) com os arquivos copiados para assets/."""
    preset, larg, alt = FORMATOS.get(formato, FORMATOS["16:9"])
    trabalhos().mkdir(parents=True, exist_ok=True)
    destino = trabalhos() / _nome(nome)
    if not (destino / "index.html").is_file():
        _cli(trabalhos(), "init", destino.name, "--skip-skills", "--non-interactive", "--skip-transcribe",
             "--resolution", preset, timeout=300)
        if (larg, alt) == (1080, 1350):          # 4:5 não tem preset: ajusta o tamanho no HTML
            h = destino / "index.html"
            t = h.read_text(encoding="utf-8")
            t = t.replace("height=1920", "height=1350").replace("height: 1920px", "height: 1350px")
            t = t.replace('data-height="1920"', 'data-height="1350"')
            h.write_text(t, encoding="utf-8")
    copiar_arquivos(destino, arquivos or [])
    return destino


def copiar_arquivos(proj: Path, arquivos: list[Path]) -> list[str]:
    pasta = proj / "assets"
    pasta.mkdir(exist_ok=True)
    feitos = []
    for a in arquivos:
        if not a.is_file() or a.stat().st_size > MAX_ARQUIVO_COPIA:
            continue
        alvo = pasta / re.sub(r"[^\w.\-]+", "-", a.name)
        if not alvo.exists() or alvo.stat().st_size != a.stat().st_size:
            shutil.copy2(a, alvo)
        feitos.append(f"assets/{alvo.name}")
    return feitos


def projeto(caminho: str) -> Path:
    p = Path(caminho).expanduser().resolve()
    if trabalhos().resolve() not in p.parents or not (p / "index.html").is_file():
        raise ValueError("isso não é um projeto HyperFrames criado com hyperframes_projeto")
    return p


def checar(proj: Path) -> str:
    """lint + check (layout, contraste e craft: trechos mortos, cenas vazias, texto que não dá tempo de ler)."""
    lint = _cli(proj, "lint", timeout=300, ok_codigos=(0, 1))
    chk = _cli(proj, "check", "--json", "--at-transitions", "--budget", "4m", timeout=420, ok_codigos=(0, 1, 2))
    resumo = _resumo_check(chk)
    return f"LINT:\n{_limpa(lint)[-1500:]}\n\nCHECK:\n{resumo}"


def _limpa(texto: str) -> str:
    return "\n".join(l for l in texto.splitlines() if "hyperframes.studio" not in l and l.strip())


def _resumo_check(saida: str) -> str:
    """O JSON do check vem por seção (lint, runtime, layout, motion, contrast, craft, audio): uma linha
    por achado, com a dica de correção."""
    ini = saida.find("{")
    try:
        dados = json.JSONDecoder().raw_decode(saida[ini:])[0] if ini >= 0 else None   # depois vêm linhas de log
    except ValueError:
        dados = None
    if not isinstance(dados, dict):
        return _limpa(saida)[-3000:]
    linhas = [f"ok={dados.get('ok')}"]
    for secao, v in dados.items():
        if not isinstance(v, dict) or "findings" not in v:
            continue
        linhas.append(f"[{secao}] erros={v.get('errorCount', 0)} avisos={v.get('warningCount', 0)}")
        for x in (v.get("findings") or [])[:15]:
            if not isinstance(x, dict) or x.get("severity") == "info":
                continue
            onde = " ".join(str(x[k]) for k in ("selector", "time") if x.get(k) not in (None, ""))
            dica = f" → {x['fixHint']}" if x.get("fixHint") else ""
            linhas.append(f"  - {x.get('severity', '')} {x.get('code', '')} {onde}: {x.get('message', '')}{dica}"[:420])
    return "\n".join(linhas)


def quadros(proj: Path, tempos: list[float], pasta_saida: Path, contra: Path | None = None) -> list[Path]:
    """Fotos do vídeo nos instantes pedidos (e, com `contra`, o quadro da referência no mesmo instante)."""
    pasta_saida.mkdir(parents=True, exist_ok=True)
    tmp = proj / ".hyperframes" / "quadros-haizen"
    shutil.rmtree(tmp, ignore_errors=True)
    args = ["snapshot", "--output", str(tmp), "--no-end", "--json"]
    if tempos:
        args += ["--at", ",".join(f"{max(0.0, float(t)):.2f}" for t in tempos[:24])]
    else:
        args += ["--review"]
    if contra:
        args += ["--against", str(contra)]
    _cli(proj, *args, timeout=600)
    feitos = []
    for f in sorted(tmp.rglob("*.png")):
        alvo = pasta_saida / f.name
        shutil.copy2(f, alvo)
        feitos.append(alvo)
    return feitos


def catalogo(busca: str = "", tag: str = "") -> str:
    args = ["catalog", "--json"]
    if busca:
        args += ["--query", busca]
    if tag:
        args += ["--tag", tag]
    saida = _cli(trabalhos() if trabalhos().is_dir() else None, *args, timeout=120)
    ini = saida.find("[")
    try:
        itens = json.JSONDecoder().raw_decode(saida[ini:])[0]
    except ValueError:
        return _limpa(saida)[-4000:]
    linhas = []
    for x in itens[:40]:
        if isinstance(x, dict):
            linhas.append(f"- {x.get('name')} ({x.get('type', '')}): {str(x.get('description') or x.get('title') or '')[:140]}"
                          f"{' · tags: ' + ', '.join(x.get('tags', [])[:6]) if x.get('tags') else ''}")
    return "\n".join(linhas) or "nada encontrado"


def adicionar(proj: Path, bloco: str) -> str:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,80}", bloco):
        raise ValueError("nome de bloco inválido")
    return _limpa(_cli(proj, "add", bloco, "--no-clipboard", "--json", timeout=300))[-3000:]


def render(proj: Path, saida: Path, qualidade: str = "looks", fps: int = 30) -> Path:
    if qualidade not in {"draft", "looks", "delivery"}:
        qualidade = "looks"
    saida.parent.mkdir(parents=True, exist_ok=True)
    tmp = proj / "renders" / saida.name
    tmp.parent.mkdir(exist_ok=True)
    _cli(proj, "render", "--quality", qualidade, "--fps", str(int(fps)), "-o", str(tmp), timeout=5400)
    shutil.copy2(tmp, saida)                      # grava no Drive de uma vez, no fim
    tmp.unlink(missing_ok=True)
    return saida

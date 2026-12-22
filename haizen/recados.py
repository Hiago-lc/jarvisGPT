"""Recados do dono para o agente NO MEIO do trabalho (o chat da tela Ao vivo).

O Claude Code chama um gancho depois de cada passo; se há recado esperando, o gancho o entrega ali
mesmo, sem parar o agente. Se ele já ia terminar, o gancho segura e ele atende antes. O que chegar
durante a checagem de qualidade é atendido logo depois (executor.atender_recados).

Cada recado é um arquivo em <dados>/recados/<trabalho>/: NNNN.json (esperando) → NNNN.lido.json.
Este arquivo também é o próprio gancho (roda sozinho, só com a biblioteca padrão).
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

ABERTURA = "RECADO DO DONO DA HAIZEN (escrito agora na tela Ao vivo, vendo o seu trabalho)"


def _pegar(d: Path) -> list[dict]:
    """Tira da espera (renomear é atômico: cada recado é entregue uma vez só)."""
    out = []
    try:
        arqs = sorted(p for p in d.glob("*.json") if not p.name.endswith(".lido.json"))
    except OSError:
        return []
    for p in arqs:
        try:
            r = json.loads(p.read_text(encoding="utf-8"))
            r["lido_em"] = time.time()
            alvo = p.with_name(p.stem + ".lido.json")
            os.replace(p, alvo)
            alvo.write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")
            out.append(r)
        except (OSError, ValueError):
            continue
    return out


def texto(recados: list[dict]) -> str:
    linhas = []
    for r in recados:
        linhas.append(f"- {r['texto']}" + (f"\n  Arquivos que ele mandou (abra com Read): {', '.join(r['arquivos'])}" if r.get("arquivos") else ""))
    return (f"{ABERTURA}:\n" + "\n".join(linhas) + "\n\nIsto vale mais que o seu plano atual. Antes do próximo passo, escreva UMA frase dizendo o que "
            "entendeu e o que vai mudar. Depois faça: mude o que ele pediu (em todas as peças da série em que couber), mantenha o resto que já "
            "está bom, exporte de novo por cima dos mesmos arquivos e siga até a entrega.")


def gancho() -> None:
    try:
        ev = json.loads(sys.stdin.read() or "{}").get("hook_event_name") or ""
    except ValueError:
        ev = ""
    recados = _pegar(Path(sys.argv[1]))
    if not recados:
        return
    t = texto(recados)
    if ev == "Stop":
        print(json.dumps({"decision": "block", "reason": t}))
    else:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": ev or "PostToolUse", "additionalContext": t}}))


# ── lado do Atlas ───────────────────────────────────────────────────────────
def pasta(tid: int) -> Path:
    from core.data_paths import data_dir
    d = Path(data_dir()) / "recados" / str(int(tid))
    d.mkdir(parents=True, exist_ok=True)
    return d


def configuracao(tid: int, python: str) -> Path:
    """O arquivo de --settings com o gancho deste trabalho."""
    cmd = f'"{python}" -S -E "{Path(__file__).resolve()}" "{pasta(tid)}"'
    h = [{"hooks": [{"type": "command", "command": cmd, "timeout": 15}]}]
    arq = pasta(tid) / "ganchos.cfg"
    arq.write_text(json.dumps({"hooks": {"PostToolUse": h, "PostToolUseFailure": h, "Stop": h}}), encoding="utf-8")
    return arq


def enviar(tid: int, mensagem: str, anexos: list | None = None) -> dict:
    from haizen import store
    t = store.trabalho(int(tid))
    if t is None:
        raise KeyError("trabalho não encontrado")
    if t["status"] != "executando":
        raise ValueError("este trabalho já parou: abra o trabalho e peça uma nova versão")
    if t["agente"] == "gerente" or t.get("executor") != "claude":
        raise ValueError("este agente não recebe recados no meio do trabalho")
    mensagem = (mensagem or "").strip()[:3000]
    arquivos = []
    if anexos:
        import shutil
        from haizen.central import anexos as _anexos
        origens = [Path(d["caminho"]) for d in _anexos.varios(anexos)]
        if not t.get("pasta"):
            raise ValueError("o agente ainda está começando: mande o arquivo em alguns segundos")
        destino = Path(t["pasta"]) / "fontes" / "referencias" / "dono"
        destino.mkdir(parents=True, exist_ok=True)
        for o in origens:
            alvo = destino / f"recado-{int(time.time())}-{len(arquivos) + 1}{o.suffix.lower()}"
            shutil.copyfile(o, alvo)
            arquivos.append(str(alvo))
    if not mensagem and not arquivos:
        raise ValueError("escreva o que você quer mudar")
    d = pasta(tid)
    n = 1 + max([int(p.name.split(".")[0]) for p in d.glob("*.json") if p.name.split(".")[0].isdigit()] or [0])
    r = {"n": n, "em": time.time(), "texto": mensagem or "Use este arquivo como referência.", "arquivos": arquivos}
    tmp = d / f"{n:04d}.tmp"
    tmp.write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, d / f"{n:04d}.json")
    if mensagem:
        from haizen import memoria
        memoria.aprender_depois(t, mensagem, "recado durante o trabalho")
    return r


def listar(tid: int) -> list[dict]:
    out = []
    for p in sorted(pasta(tid).glob("*.json")):
        try:
            out.append(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return sorted(out, key=lambda r: r["n"])


def pegar(tid: int) -> list[dict]:
    return _pegar(pasta(tid))


def para_a_checagem(tid: int) -> str:
    """O diretor de criação precisa saber o que o dono mudou, senão manda desfazer."""
    rs = [r["texto"] for r in listar(tid)]
    return ("\nMUDANÇAS QUE O DONO PEDIU durante o trabalho (valem MAIS que o pedido original e que as suas preferências; confira se foram "
            "feitas e nunca peça para desfazer):\n" + "\n".join(f"- {x}" for x in rs) + "\n") if rs else ""


if __name__ == "__main__":
    gancho()

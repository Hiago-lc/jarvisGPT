"""Aprovar pelo WhatsApp: quando uma entrega fica pronta, o Atlas manda no SEU WhatsApp (o da Rotina)
o resumo, o link da prévia e como responder. Você responde na mesma conversa:

    aprovar 123            → aprova o trabalho 123
    ajustar 123: texto     → pede nova versão com esse ajuste
    aprovar / ajustar: …   → sem número, vale para a última entrega avisada (se só houver uma pendente)

Só lê a conversa com o seu número (nunca de cliente), só aceita os comandos acima e processa cada
mensagem uma vez. A conversa é olhada a cada minuto enquanto houver entrega esperando.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

from haizen import store

PREFIXO = "📦 Atlas"
_CMD = re.compile(r"^\s*(aprovar|aprova|aprovado|aprovo|ok|ajustar|ajusta|ajuste|refazer)\b\s*#?(\d+)?\s*[:\-–,]?\s*(.*)$",
                  re.I | re.S)


def _arq() -> Path:
    return store.caminho_banco().parent / "aprovacao_whatsapp.json"


def _estado() -> dict:
    try:
        return json.loads(_arq().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"vistos": [], "avisados": [], "ultimo": 0}


def _gravar(e: dict) -> None:
    e["vistos"] = e.get("vistos", [])[-300:]
    e["avisados"] = e.get("avisados", [])[-100:]
    _arq().write_text(json.dumps(e, ensure_ascii=False), encoding="utf-8")


def ativo() -> bool:
    try:
        from haizen import rotina
        c = rotina.config()
        return bool(c.get("aprovacao_whatsapp", True)) and bool(rotina.contato_do_dono())
    except Exception:  # noqa: BLE001
        return False


def _link(tid: int) -> str:
    base = (os.environ.get("HAIZEN_URL_PUBLICA") or "").rstrip("/")
    return f"{base}/#/agentes/{tid}" if base else f"(abra a central: Agentes, trabalho {tid})"


def mensagem(t: dict) -> str:
    cli = store.cliente_por_id(t.get("cliente_id")) if t.get("cliente_id") else None
    titulo = t.get("titulo") or (t.get("pedido") or "")[:60]
    finais = []
    if t.get("pasta") and Path(t["pasta"]).is_dir():
        finais = [f.name for f in Path(t["pasta"]).iterdir() if f.is_file() and f.suffix.lower() in
                  {".png", ".jpg", ".jpeg", ".mp4", ".pdf", ".mov"}][:6]
    linhas = [f"{PREFIXO} · entrega pronta (nº {t['id']})",
              f"{t['agente']}{f' · {cli['nome']}' if cli else ''}: {titulo}"]
    if finais:
        linhas.append("Arquivos: " + ", ".join(finais))
    linhas += [f"Ver a prévia: {_link(t['id'])}", "",
               f"Responda aqui: *aprovar {t['id']}*  ou  *ajustar {t['id']}: o que mudar*"]
    return "\n".join(linhas)


def _enviar(texto: str) -> bool:
    from haizen import rotina
    from core import whatsapp_web
    ok, _c, res = whatsapp_web.run_op({"op": "send", "recipient": rotina.contato_do_dono(), "text": texto[:3000]},
                                      timeout=60)
    if not ok:
        print(f"[Aprovação WhatsApp] não enviou: {res}")
    return bool(ok)


def avisar_entrega(t: dict) -> None:
    """Chamado quando um trabalho fica aguardando aprovação (em segundo plano)."""
    if not ativo():
        return

    def rodar():
        e = _estado()
        if t["id"] in e.get("avisados", []):
            return
        if _enviar(mensagem(t)):
            e = _estado()
            e.setdefault("avisados", []).append(t["id"])
            e["ultimo"] = t["id"]
            _gravar(e)
            vigiar()
    threading.Thread(target=rodar, daemon=True, name="aprovacao-whatsapp").start()


def interpretar(texto: str, ultimo: int, pendentes: list[int]) -> tuple[str, int, str] | None:
    """('aprovar'|'ajustar', id, ajuste) ou None se a mensagem não é um comando."""
    t = (texto or "").strip()
    if not t or t.startswith(("📦", "⚠", "✅", "☀")):       # mensagens do próprio Atlas
        return None
    m = _CMD.match(t)
    if not m:
        return None
    verbo, num, resto = m.group(1).lower(), m.group(2), (m.group(3) or "").strip()
    acao = "ajustar" if verbo.startswith(("ajust", "refaz")) else "aprovar"
    if num:
        tid = int(num)
    elif len(pendentes) == 1:
        tid = pendentes[0]
    elif ultimo in pendentes and acao == "aprovar" and verbo != "ok":
        tid = ultimo
    else:
        return None
    if tid not in pendentes:
        return None
    if acao == "ajustar" and not resto:
        return None
    return acao, tid, resto


def _responder(texto: str) -> None:
    try:
        _enviar(texto)
    except Exception as e:  # noqa: BLE001
        print(f"[Aprovação WhatsApp] {e}")


def processar(mensagens: list[dict]) -> list[str]:
    """Aplica os comandos novos da conversa. Devolve o que foi feito (para teste/registro)."""
    from haizen import servicos
    e = _estado()
    vistos = set(e.get("vistos", []))
    pendentes = [t["id"] for t in store.listar_trabalhos("aguardando_aprovacao", 200)]
    feitos = []
    for m in mensagens:
        mid = m.get("id") or f"{m.get('hora')}|{m.get('texto')}"
        if mid in vistos or m.get("tipo") not in (None, "texto"):
            continue
        vistos.add(mid)
        cmd = interpretar(m.get("texto", ""), e.get("ultimo", 0), pendentes)
        if not cmd:
            continue
        acao, tid, resto = cmd
        try:
            if acao == "aprovar":
                servicos.aprovar(tid, resto)
                _responder(f"{PREFIXO} · ✅ trabalho {tid} aprovado.")
            else:
                novo = servicos.refazer(tid, resto)
                from haizen import worker
                worker.iniciar()
                _responder(f"{PREFIXO} · nova versão do {tid} na fila (nº {novo['id']}): {resto[:120]}")
            pendentes = [p for p in pendentes if p != tid]
            feitos.append(f"{acao} {tid}")
        except Exception as ex:  # noqa: BLE001
            _responder(f"{PREFIXO} · não consegui {acao} o {tid}: {ex}")
    e["vistos"] = list(vistos)
    _gravar(e)
    return feitos


_VIGIA = {"thread": None}


def vigiar() -> None:
    """Olha a conversa a cada minuto enquanto houver entrega avisada esperando."""
    if _VIGIA["thread"] and _VIGIA["thread"].is_alive():
        return

    def laco():
        from haizen import rotina
        from core import whatsapp_web
        while True:
            e = _estado()
            pend = {t["id"] for t in store.listar_trabalhos("aguardando_aprovacao", 200)}
            if not ativo() or not (pend & set(e.get("avisados", []))):
                return
            try:
                ok, _c, res = whatsapp_web.run_op({"op": "read", "recipient": rotina.contato_do_dono(), "count": 12},
                                                  timeout=60)
                if ok and isinstance(res, list):
                    processar(res)
            except Exception as ex:  # noqa: BLE001
                print(f"[Aprovação WhatsApp] {ex}")
            time.sleep(60)
    _VIGIA["thread"] = threading.Thread(target=laco, daemon=True, name="aprovacao-whatsapp-vigia")
    _VIGIA["thread"].start()

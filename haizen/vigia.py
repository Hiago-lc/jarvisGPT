"""Vigia do Atlas: a cada 5 minutos confere se o essencial está de pé e avisa quando algo cai
(e quando volta). Avisos: na central, no seu WhatsApp e, se configurado, no app ntfy do celular
(push grátis: instale o app "ntfy", assine o tópico e coloque o mesmo nome na Rotina).

O que olha: Drive montado e respondendo, espaço em disco, backup em dia, trabalho travado na
fila, login do Claude Code e a semana da assinatura perto do fim.

Para saber se o SERVIDOR INTEIRO caiu, ele próprio não consegue avisar: para isso existe
/saude (sem login, só "ok" ou os códigos dos problemas), que um monitor externo gratuito
(UptimeRobot, por exemplo) consulta e avisa no seu celular quando não responde.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

from haizen import store

INTERVALO = 300
TRAVADO_H = 3.0


def _arq_estado() -> Path:
    return store.caminho_banco().parent / "vigia.json"


def _estado() -> dict:
    try:
        return json.loads(_arq_estado().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"ativos": {}, "ultima": 0}


def _gravar(e: dict) -> None:
    try:
        _arq_estado().write_text(json.dumps(e, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


# ── Verificações (cada uma devolve None se ok, ou o texto do problema) ─────────────────────
def _drive() -> str | None:
    raiz = os.environ.get("HAIZEN_RAIZ_DRIVE")
    if not raiz:
        return None
    try:            # com o rclone travado, até listar a pasta trava: por isso num processo com tempo
        r = subprocess.run(["ls", raiz], capture_output=True, timeout=20, stdin=subprocess.DEVNULL)
        if r.returncode != 0 or not r.stdout.strip():
            return f"O Google Drive não está respondendo ({raiz} vazio ou inacessível). Rode: sudo jarvis drive"
    except subprocess.TimeoutExpired:
        return "O Google Drive travou (a pasta não respondeu em 20 s). Rode: sudo systemctl restart rclone-drive"
    except OSError as e:
        return f"Não consegui olhar o Drive ({e})."
    return None


def _disco() -> str | None:
    try:
        u = shutil.disk_usage(store.caminho_banco().parent)
    except OSError:
        return None
    livre_gb = u.free / 1e9
    if livre_gb < 3 or u.free / u.total < 0.05:
        return f"Pouco espaço no servidor: {livre_gb:.1f} GB livres."
    return None


def _backup() -> str | None:
    try:
        from haizen import rotina
        c = rotina.config()
        if not c.get("backup_ativo"):
            return None
        ultimo = c.get("ultimo_backup") or ""
        if c.get("ultimo_backup_erro"):
            return f"O backup falhou: {c['ultimo_backup_erro']}"
        if not ultimo:
            return None
        dias = (dt.date.today() - dt.date.fromisoformat(ultimo)).days
        if dias >= 2:
            return f"O último backup é de {dias} dias atrás."
    except Exception:  # noqa: BLE001
        return None
    return None


def _fila() -> str | None:
    limite = time.time() - TRAVADO_H * 3600
    for t in store.listar_trabalhos("executando", 20):
        if (t.get("atualizado_em") or time.time()) < limite:
            return f"O trabalho {t['id']} ({t.get('titulo') or t['agente']}) está rodando há mais de {TRAVADO_H:.0f} h."
    return None


def _claude() -> str | None:
    try:
        from haizen import assinatura
        if not assinatura._login():
            return "O Claude Code está desconectado: os agentes não rodam. Rode: sudo jarvis claude"
    except Exception:  # noqa: BLE001
        return None
    return None


def _limite() -> str | None:
    try:
        from haizen import assinatura
        a = assinatura.limites()
        s = a.get("semana") or {}
        if s.get("pct", 0) >= 90:
            return f"A semana da assinatura está em {round(s['pct'])}%: o modo econômico está segurando o que dá."
    except Exception:  # noqa: BLE001
        return None
    return None


VERIFICACOES = {"drive": ("Drive", _drive), "disco": ("Disco", _disco), "backup": ("Backup", _backup),
                "fila": ("Fila", _fila), "claude": ("Claude Code", _claude), "limite": ("Limite", _limite)}


def verificar() -> dict:
    """Roda tudo e devolve {codigo: problema} (vazio = tudo bem)."""
    out = {}
    for cod, (_nome, f) in VERIFICACOES.items():
        try:
            p = f()
        except Exception as e:  # noqa: BLE001
            p = None
            print(f"[Vigia] {cod}: {e}")
        if p:
            out[cod] = p
    return out


# ── Avisos ────────────────────────────────────────────────────────────────────────────────
def _ntfy(titulo: str, texto: str, urgente: bool) -> None:
    from haizen import rotina
    topico = (rotina.config().get("ntfy_topico") or "").strip()
    if not topico:
        return
    url = topico if topico.startswith("http") else f"https://ntfy.sh/{topico}"
    req = urllib.request.Request(url, data=texto.encode("utf-8"), method="POST", headers={
        "Title": titulo.encode("utf-8").decode("latin-1", "ignore"), "Priority": "high" if urgente else "default",
        "Tags": "warning" if urgente else "white_check_mark"})
    try:
        urllib.request.urlopen(req, timeout=10).read()
    except Exception as e:  # noqa: BLE001
        print(f"[Vigia] ntfy: {e}")


def _whatsapp(texto: str) -> None:
    try:
        from haizen import rotina
        contato = rotina.contato_do_dono()
        if not contato or not rotina.config().get("vigia_whatsapp", True):
            return
        from core import whatsapp_web
        whatsapp_web.run_op({"op": "send", "recipient": contato, "text": texto[:1500]}, timeout=60)
    except Exception as e:  # noqa: BLE001
        print(f"[Vigia] WhatsApp: {e}")


def avisar(titulo: str, texto: str, urgente: bool = True) -> None:
    try:
        from haizen import notificar
        notificar.avisar(titulo, texto, "erro" if urgente else "info", "#/painel")
    except Exception:  # noqa: BLE001
        pass
    threading.Thread(target=_ntfy, args=(titulo, texto, urgente), daemon=True).start()
    threading.Thread(target=_whatsapp, args=(f"⚠ Atlas · {titulo}\n{texto}" if urgente else f"✅ Atlas · {titulo}\n{texto}",),
                     daemon=True).start()


def rodada() -> dict:
    """Uma checagem: avisa os problemas novos e os que voltaram ao normal."""
    est = _estado()
    agora = verificar()
    antes = est.get("ativos", {})
    for cod, prob in agora.items():
        if cod not in antes:
            avisar(f"{VERIFICACOES[cod][0]} com problema", prob, True)
    for cod in antes:
        if cod not in agora:
            avisar(f"{VERIFICACOES[cod][0]} normal de novo", "Voltou a funcionar.", False)
    est.update(ativos=agora, ultima=time.time())
    _gravar(est)
    return agora


CRITICOS = {"drive", "disco", "claude"}


def saude_publica() -> tuple[dict, int]:
    """Para o monitor externo (sem login): só os códigos, nenhum detalhe. 503 se algo crítico caiu."""
    est = _estado()
    ativos = sorted(est.get("ativos", {}))
    velho = time.time() - (est.get("ultima") or 0) > 3 * INTERVALO     # o vigia parou de rodar
    critico = bool(CRITICOS & set(ativos)) or velho
    return {"ok": not critico, "problemas": ativos, "vigia_parado": velho}, (503 if critico else 200)


def situacao() -> dict:
    est = _estado()
    return {"problemas": est.get("ativos", {}), "ultima": est.get("ultima", 0),
            "itens": [{"codigo": c, "nome": n, "ok": c not in est.get("ativos", {}),
                       "texto": est.get("ativos", {}).get(c, "")} for c, (n, _f) in VERIFICACOES.items()]}

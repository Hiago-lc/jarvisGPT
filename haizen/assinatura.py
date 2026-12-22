"""Limites da assinatura do Claude (sessão de 5 h e semana), os mesmos números do /usage do
Claude Code e da tela "Seu uso" do claude.ai.

De onde vem: o endpoint que o próprio Claude Code consulta (api.anthropic.com/api/oauth/usage),
com o login que o Claude Code já tem neste computador/servidor. Só LEMOS esse login: nunca
renovamos nem regravamos o token (renovar aqui trocaria o token de refresh e derrubaria o Claude
Code dos agentes). Se o token venceu, mostramos o último número guardado com a hora dele; o Claude
Code renova o login sozinho na próxima vez que um agente rodar. O token nunca sai desta função.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

URL = "https://api.anthropic.com/api/oauth/usage"
CACHE_S = 60
_cache: dict = {}

JANELAS = {"five_hour": ("sessao", 5 * 3600), "seven_day": ("semana", 7 * 86400),
           "seven_day_opus": ("semana_opus", 7 * 86400), "seven_day_sonnet": ("semana_sonnet", 7 * 86400)}


def _arquivo_login() -> Path:
    base = os.environ.get("CLAUDE_CONFIG_DIR")
    return (Path(base) if base else Path.home() / ".claude") / ".credentials.json"


def _login() -> dict:
    """{token, expira (s), plano} do login do Claude Code, ou {} se não houver."""
    tok = os.environ.get("CLAUDE_CODE_OAUTH_TOKEN")
    if tok:
        return {"token": tok, "expira": 0, "plano": ""}
    try:
        d = json.loads(_arquivo_login().read_text(encoding="utf-8")).get("claudeAiOauth") or {}
    except (OSError, ValueError):
        return {}
    if not d.get("accessToken"):
        return {}
    return {"token": d["accessToken"], "expira": (d.get("expiresAt") or 0) / 1000, "plano": d.get("subscriptionType") or ""}


def _buscar(token: str) -> dict:
    req = urllib.request.Request(URL, headers={
        "Authorization": f"Bearer {token}", "anthropic-beta": "oauth-2025-04-20",
        "Content-Type": "application/json", "User-Agent": "haizen-atlas"})
    with urllib.request.urlopen(req, timeout=12) as r:
        return json.loads(r.read().decode("utf-8"))


def _quando(iso: str | None) -> float:
    if not iso:
        return 0.0
    try:
        return dt.datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def janela(bruto: dict | None, duracao: int, agora: float) -> dict | None:
    """Uma janela pronta para a tela: % usada, quando reinicia e quanto do tempo já passou."""
    if not isinstance(bruto, dict) or bruto.get("utilization") is None:
        return None
    pct = float(bruto["utilization"])
    fim = _quando(bruto.get("resets_at"))
    passado = None
    if fim:
        passado = max(0.0, min(1.0, 1 - (fim - agora) / duracao))
    previsao = None                    # % no fim da janela, no ritmo atual
    if passado and passado > 0.04:
        previsao = pct / passado
    return {"pct": round(pct, 1), "reinicia_em": fim or None, "passado": passado, "previsao": previsao,
            "decorrido_s": int(passado * duracao) if passado is not None else None, "duracao_s": duracao}


def veredito(semana: dict | None, sessao: dict | None) -> dict:
    """A frase de cima ("Dentro do previsto…") a partir do ritmo da semana (e da sessão)."""
    alvo = semana or sessao
    if not alvo:
        return {"nivel": "?", "texto": ""}
    if alvo["pct"] >= 100:
        return {"nivel": "limite", "texto": "Limite atingido. Os agentes voltam quando a janela reiniciar."}
    p = alvo.get("previsao")
    if p is None:
        return {"nivel": "ok", "texto": "Janela recém-começada."}
    if p <= 85:
        return {"nivel": "ok", "texto": "Dentro do previsto. Você deve chegar à redefinição com folga."}
    if p <= 100:
        return {"nivel": "atencao", "texto": "No limite do previsto. Dá para chegar à redefinição, sem muita sobra."}
    # quando bate 100% no ritmo atual
    falta = (100 - alvo["pct"]) / max(0.0001, alvo["pct"] / max(1, alvo["decorrido_s"] or 1))
    quando = time.time() + falta
    return {"nivel": "alto", "texto": "Acima do previsto: nesse ritmo o limite chega antes da redefinição.",
            "limite_em": quando}


def liberado(d: dict) -> bool:
    """Números FRESCOS dizendo que nenhuma janela está no limite."""
    vistas = [d[n] for n, _ in JANELAS.values() if d.get(n)]
    return bool(d.get("ok") and not d.get("velho") and vistas and all(j["pct"] < 99 for j in vistas))


def esquecer() -> None:
    _cache.clear()


def limites(forcar: bool = False) -> dict:
    """Os limites da assinatura (com cache de 60 s)."""
    agora = time.time()
    if not forcar and _cache.get("em") and agora - _cache["em"] < CACHE_S:
        return _cache["dados"]
    login = _login()
    anterior = _cache.get("dados")
    if not login:
        dados = {"ok": False, "erro": "O Claude Code não está conectado aqui (rode: sudo jarvis claude)."}
    elif login["expira"] and login["expira"] < agora:
        dados = dict(anterior or {}, ok=bool(anterior and anterior.get("sessao")), velho=True,
                     erro="O login do Claude Code está para renovar; os números voltam quando um agente rodar.")
    else:
        try:
            bruto = _buscar(login["token"])
            dados = {"ok": True, "plano": login["plano"], "atualizado_em": agora}
            for chave, (nome, dur) in JANELAS.items():
                dados[nome] = janela(bruto.get(chave), dur, agora)
            dados["veredito"] = veredito(dados["semana"], dados["sessao"])
        except urllib.error.HTTPError as e:
            dados = dict(anterior or {}, ok=bool(anterior and anterior.get("sessao")), velho=True,
                         erro=f"O Claude não informou o uso agora (HTTP {e.code}).")
        except (urllib.error.URLError, TimeoutError, ValueError, OSError) as e:
            dados = dict(anterior or {}, ok=bool(anterior and anterior.get("sessao")), velho=True,
                         erro=f"Sem conexão com o Claude para ler o uso ({type(e).__name__}).")
    _cache.update(em=agora, dados=dados)
    return dados

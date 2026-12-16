"""Modo econômico da fila: decide, antes de cada trabalho, se dá para gastar o limite da
assinatura agora. Usa os números reais do "Seu uso" (haizen.assinatura).

- Sessão (5 h) em 92%+ ou semana em 95%+: só os urgentes rodam; o resto espera a janela reiniciar.
- Semana acima do ritmo (no ritmo atual passaria de 100% antes de reiniciar): os pesados (vídeo,
  sites...) esperam e os leves seguem.
- Sem os números (login vencido, sem internet): a fila anda normal.
Nada é cancelado: o que fica segurado continua na fila e você pode marcar como urgente.
"""
from __future__ import annotations

import time

SESSAO_MAX = 92.0
SEMANA_MAX = 95.0
RITMO_MAX = 105.0          # % previsto no fim da semana para segurar os pesados


def decisao(limites: dict | None = None, cfg: dict | None = None) -> dict:
    from haizen import assinatura, uso
    cfg = cfg if cfg is not None else uso.config().get("economia", {})
    normal = {"modo": "normal", "segurar": [], "so_urgentes": False, "motivo": "", "ate": 0}
    if not cfg.get("ativa", True):
        return normal
    try:
        a = limites if limites is not None else assinatura.limites()
    except Exception:  # noqa: BLE001 - sem os números, não segura nada
        return normal
    sessao, semana = a.get("sessao"), a.get("semana")
    if a.get("velho") and a.get("atualizado_em") and time.time() - a["atualizado_em"] > 3 * 3600:
        return normal                                      # números velhos demais para decidir
    if sessao and sessao.get("pct", 0) >= SESSAO_MAX:
        return {"modo": "so_urgentes", "segurar": [], "so_urgentes": True, "ate": sessao.get("reinicia_em") or 0,
                "motivo": f"A sessão está em {round(sessao['pct'])}% do limite: só os urgentes rodam até ela reiniciar."}
    if semana and semana.get("pct", 0) >= SEMANA_MAX:
        return {"modo": "so_urgentes", "segurar": [], "so_urgentes": True, "ate": semana.get("reinicia_em") or 0,
                "motivo": f"A semana está em {round(semana['pct'])}% do limite: só os urgentes rodam até ela reiniciar."}
    if semana and (semana.get("previsao") or 0) > RITMO_MAX and (semana.get("passado") or 0) > 0.1:
        pesados = list(cfg.get("pesados") or [])
        if pesados:
            return {"modo": "leve", "segurar": pesados, "so_urgentes": False, "ate": 0,
                    "motivo": f"A semana está acima do ritmo ({round(semana['pct'])}% usados): vídeos e outros "
                              "trabalhos pesados esperam; os leves seguem."}
    return normal

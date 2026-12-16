"""Gestor de risco: regras fixas, em código. Ele pode vetar qualquer proposta dos analistas e é quem
decide o TAMANHO da posição (pelo risco até o stop), nunca o modelo."""
from __future__ import annotations

import math

PADRAO = {
    "risco_por_operacao": 1.0,      # % do patrimônio perdido se o stop for atingido
    "max_por_posicao": 20.0,        # % do patrimônio em um ativo
    "max_posicoes": 8,
    "max_por_classe": {"acao": 80.0, "fii": 30.0, "etf": 40.0, "bdr": 30.0, "cripto": 10.0},
    "perda_max_mes": 6.0,           # % do patrimônio no mês: passou, não abre posição nova até o mês virar
    "rr_minimo": 1.5,               # (alvo - entrada) / (entrada - stop)
    "stop_max": 12.0,               # % abaixo da entrada (swing trade)
    "stop_min_atr": 1.0,            # stop a pelo menos 1 ATR da entrada (não ser violinado pelo ruído)
    "liquidez_minima": 5_000_000,   # R$ por dia (média de 20 pregões), só B3
}


def regras(cfg: dict | None = None) -> dict:
    r = {**PADRAO, **{k: v for k, v in (cfg or {}).items() if k in PADRAO}}
    r["max_por_classe"] = {**PADRAO["max_por_classe"], **((cfg or {}).get("max_por_classe") or {})}
    return r


def avaliar(p: dict, estado: dict, ind: dict, r: dict) -> dict:
    """p: {"ticker","classe","entrada","stop","alvo"}; estado: carteira.estado(); ind: indicadores.resumo().
    Devolve {"ok", "motivos": [...], "qtd", "valor", "risco_rs"}."""
    motivos = []
    entrada, stop, alvo = float(p.get("entrada") or 0), float(p.get("stop") or 0), float(p.get("alvo") or 0)
    patrimonio = estado["patrimonio"]
    if entrada <= 0 or stop <= 0 or alvo <= 0:
        return {"ok": False, "motivos": ["proposta sem entrada, stop ou alvo"], "qtd": 0, "valor": 0, "risco_rs": 0}
    if stop >= entrada:
        motivos.append("stop acima da entrada (só operamos comprados)")
    if alvo <= entrada:
        motivos.append("alvo abaixo da entrada")
    dist = (entrada - stop) / entrada * 100
    if dist > r["stop_max"]:
        motivos.append(f"stop a {dist:.1f}% da entrada (máximo {r['stop_max']}%)")
    atr = ind.get("atr14")
    if atr and entrada - stop < r["stop_min_atr"] * atr * 0.999:
        motivos.append(f"stop apertado: {entrada - stop:.2f} de distância, menos que {r['stop_min_atr']} ATR ({atr:.2f})")
    if entrada > stop and (alvo - entrada) / (entrada - stop) < r["rr_minimo"]:
        motivos.append(f"retorno/risco {(alvo - entrada) / (entrada - stop):.2f} (mínimo {r['rr_minimo']})")
    preco = ind.get("preco")
    if preco and abs(entrada / preco - 1) > 0.05:
        motivos.append(f"entrada {entrada:.2f} longe do preço atual {preco:.2f} (mais de 5%)")
    if p["classe"] != "cripto" and (ind.get("volume_fin_medio") or 0) < r["liquidez_minima"]:
        motivos.append(f"pouca liquidez (R$ {ind.get('volume_fin_medio', 0):,.0f}/dia)".replace(",", "."))
    if any(x["ticker"] == p["ticker"] for x in estado["posicoes"]):
        motivos.append("já temos esse ativo na carteira")
    if any(x["ticker"] == p["ticker"] for x in estado.get("pendentes", [])):
        motivos.append("já existe uma ordem pendente desse ativo")
    if len(estado["posicoes"]) + len(estado.get("pendentes", [])) >= r["max_posicoes"]:
        motivos.append(f"carteira cheia ({r['max_posicoes']} posições)")
    if estado["resultado_mes_pct"] <= -r["perda_max_mes"]:
        motivos.append(f"perda do mês em {estado['resultado_mes_pct']:.1f}%: novas entradas travadas até o mês virar")

    # tamanho: arrisca X% do patrimônio até o stop, limitado pelo teto por posição, por classe e pelo caixa
    risco_rs = patrimonio * r["risco_por_operacao"] / 100
    qtd = risco_rs / max(entrada - stop, 1e-9)
    teto = patrimonio * r["max_por_posicao"] / 100
    na_classe = sum(x["valor"] for x in estado["posicoes"] if x["classe"] == p["classe"]) + \
        sum(x["valor"] for x in estado.get("pendentes", []) if x["classe"] == p["classe"])
    teto_classe = patrimonio * r["max_por_classe"].get(p["classe"], 100) / 100 - na_classe
    reservado = sum(x["valor"] for x in estado.get("pendentes", []))
    valor_max = max(0.0, min(teto, teto_classe, estado["caixa"] - reservado))
    qtd = min(qtd, valor_max / entrada)
    qtd = round(qtd, 6) if p["classe"] == "cripto" else math.floor(qtd)
    if qtd <= 0 or qtd * entrada < 50:
        motivos.append("sem espaço: teto da classe, da posição ou do caixa já usado")
        qtd = 0
    return {"ok": not motivos, "motivos": motivos, "qtd": qtd, "valor": round(qtd * entrada, 2),
            "risco_rs": round(qtd * max(entrada - stop, 0), 2)}

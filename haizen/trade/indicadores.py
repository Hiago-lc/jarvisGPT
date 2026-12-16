"""Indicadores e sinais de swing trade, calculados em código (o modelo não faz conta).

Com o histórico do plano gratuito (~63 pregões), dá para médias de até 50 dias, IFR, ATR, MACD e
rompimentos de 20 dias. As regras de entrada aqui são só a TRIAGEM: elas dizem quais ativos merecem
o olhar dos analistas. A decisão de propor, e o veto, vêm depois.
"""
from __future__ import annotations

import math


def mm(v: list[float], n: int) -> float | None:
    return sum(v[-n:]) / n if len(v) >= n else None


def mme(v: list[float], n: int) -> list[float]:
    if not v:
        return []
    k, out = 2 / (n + 1), [v[0]]
    for x in v[1:]:
        out.append(x * k + out[-1] * (1 - k))
    return out


def ifr(v: list[float], n: int = 14) -> float | None:
    if len(v) <= n:
        return None
    ganhos = perdas = 0.0
    for a, b in zip(v[-n - 1:-1], v[-n:]):
        d = b - a
        ganhos += max(d, 0)
        perdas += max(-d, 0)
    if perdas == 0:
        return 100.0
    rs = (ganhos / n) / (perdas / n)
    return 100 - 100 / (1 + rs)


def atr(barras: list[dict], n: int = 14) -> float | None:
    if len(barras) <= n:
        return None
    trs = []
    for ant, b in zip(barras[:-1], barras[1:]):
        trs.append(max(b["h"] - b["l"], abs(b["h"] - ant["c"]), abs(b["l"] - ant["c"])))
    return sum(trs[-n:]) / n


def macd(v: list[float]) -> tuple[float, float] | None:
    if len(v) < 35:
        return None
    linha = [a - b for a, b in zip(mme(v, 12), mme(v, 26))]
    sinal = mme(linha, 9)
    return linha[-1], sinal[-1]


def resumo(barras: list[dict]) -> dict:
    """Tudo que os analistas e o gestor de risco precisam de um ativo, num dicionário pequeno."""
    if len(barras) < 25:
        return {"ok": False, "motivo": f"histórico curto ({len(barras)} pregões)"}
    c = [b["c"] for b in barras]
    preco = c[-1]
    m20, m50 = mm(c, 20), mm(c, 50)
    a = atr(barras)
    vol_fin = [b["c"] * b["v"] for b in barras[-20:]]
    max20 = max(b["h"] for b in barras[-21:-1])
    min20 = min(b["l"] for b in barras[-21:-1])
    mc = macd(c)
    ret = lambda n: round((c[-1] / c[-1 - n] - 1) * 100, 2) if len(c) > n else None  # noqa: E731
    vol_anual = None
    if len(c) > 21:
        r = [math.log(b / a_) for a_, b in zip(c[-22:-1], c[-21:])]
        media = sum(r) / len(r)
        vol_anual = round(math.sqrt(sum((x - media) ** 2 for x in r) / (len(r) - 1)) * math.sqrt(252) * 100, 1)
    return {
        "ok": True, "preco": round(preco, 4), "mm20": _r(m20), "mm50": _r(m50),
        "ifr14": _r(ifr(c), 1), "atr14": _r(a), "atr_pct": _r(a / preco * 100 if a else None, 2),
        "max20": _r(max20), "min20": _r(min20),
        "macd": _r(mc[0]) if mc else None, "macd_sinal": _r(mc[1]) if mc else None,
        "ret_5d": ret(5), "ret_20d": ret(20), "ret_60d": ret(60) if len(c) > 60 else None,
        "vol_anual": vol_anual,
        "volume_fin_medio": round(sum(vol_fin) / len(vol_fin)),
        "volume_hoje_vs_medio": _r((barras[-1]["c"] * barras[-1]["v"]) / (sum(vol_fin) / len(vol_fin)), 2) if sum(vol_fin) else None,
        "pregoes": len(barras),
    }


def _r(x, n: int = 4):
    return round(x, n) if isinstance(x, (int, float)) else None


def sinais(r: dict) -> list[str]:
    """Etiquetas de triagem para swing trade (comprado). Vazio = nada a olhar."""
    if not r.get("ok"):
        return []
    s = []
    p, m20, m50 = r["preco"], r.get("mm20"), r.get("mm50")
    tendencia_alta = m20 and p > m20 and (m50 is None or m20 > m50)
    if tendencia_alta and r.get("ifr14") is not None and 38 <= r["ifr14"] <= 55 and r.get("ret_5d", 0) < 0:
        s.append("recuo em tendência de alta")
    if r.get("max20") and p > r["max20"] and (r.get("volume_hoje_vs_medio") or 0) >= 1.2:
        s.append("rompimento de 20 dias com volume")
    if r.get("macd") is not None and r.get("macd_sinal") is not None and tendencia_alta and r["macd"] > r["macd_sinal"] and r["macd"] < 0:
        s.append("virada do MACD abaixo de zero")
    if r.get("ifr14") is not None and r["ifr14"] < 30 and m50 and p > m50 * 0.95:
        s.append("sobrevenda perto da média de 50")
    return s


def placar(r: dict) -> float:
    """Ordena os candidatos: tendência, momento, liquidez; penaliza volatilidade alta."""
    if not r.get("ok"):
        return -1e9
    pts = 0.0
    if r.get("mm20") and r["preco"] > r["mm20"]:
        pts += 1
    if r.get("mm50") and r.get("mm20") and r["mm20"] > r["mm50"]:
        pts += 1
    pts += max(-2.0, min(2.0, (r.get("ret_20d") or 0) / 5))
    pts += min(1.5, math.log10(max(1, r.get("volume_fin_medio") or 1)) - 6)     # R$ 1 mi = 0 ponto
    pts -= max(0.0, ((r.get("vol_anual") or 0) - 45) / 20)
    return round(pts + len(sinais(r)) * 1.5, 2)

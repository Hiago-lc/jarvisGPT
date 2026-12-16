"""Carteira SIMULADA (dinheiro fictício). Nenhuma ordem sai daqui para corretora nenhuma.

Como o mercado é simulado:
- Compra: a ideia aprovada vira ordem PENDENTE com preço-limite (a entrada). Ela executa quando a
  cotação (com o atraso do plano) chega até lá, com custo e escorregão; vence em 3 pregões.
- Saída: stop e alvo conferidos nas cotações durante o pregão e nas barras do dia (mínima/máxima).
  Se o ativo abrir além do stop (gap), sai pela abertura, como aconteceria de verdade.
- Custos: B3 0,03% (emolumentos e liquidação) + 0,10% de escorregão; cripto 0,10% + 0,10%.
"""
from __future__ import annotations

import datetime as dt
import json
import sqlite3
import time
from contextlib import contextmanager

from haizen.trade import dados

CUSTO = {"cripto": 0.0010}
CUSTO_B3 = 0.0003
ESCORREGAO = 0.0010
VALIDADE_PREGOES = 3

_SCHEMA = """
CREATE TABLE IF NOT EXISTS conta (id INTEGER PRIMARY KEY CHECK (id = 1), inicial REAL, caixa REAL, criada_em REAL);
CREATE TABLE IF NOT EXISTS ideias (
  id INTEGER PRIMARY KEY AUTOINCREMENT, criada_em REAL, rodada TEXT, ticker TEXT, classe TEXT, acao TEXT,
  entrada REAL, stop REAL, alvo REAL, tese TEXT, contra TEXT, confianca TEXT, analistas TEXT,
  veredito TEXT, motivos TEXT, qtd REAL, situacao TEXT);
CREATE TABLE IF NOT EXISTS posicoes (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ticker TEXT, classe TEXT, qtd REAL, preco REAL, stop REAL, alvo REAL,
  stop_inicial REAL, aberta_em REAL, ideia_id INTEGER, tese TEXT, status TEXT DEFAULT 'aberta',
  fechada_em REAL, preco_saida REAL, motivo_saida TEXT, resultado REAL, ultimo REAL, ultimo_em REAL);
CREATE TABLE IF NOT EXISTS ordens (
  id INTEGER PRIMARY KEY AUTOINCREMENT, criada_em REAL, ticker TEXT, classe TEXT, lado TEXT, qtd REAL,
  limite REAL, stop REAL, alvo REAL, ideia_id INTEGER, posicao_id INTEGER, status TEXT DEFAULT 'pendente',
  executada_em REAL, preco REAL, custos REAL, motivo TEXT, vence_em REAL);
CREATE TABLE IF NOT EXISTS patrimonio (dia TEXT PRIMARY KEY, total REAL, caixa REAL, investido REAL);
"""


@contextmanager
def _con():
    con = sqlite3.connect(dados.pasta() / "carteira.db", timeout=30)
    con.row_factory = sqlite3.Row
    try:
        con.executescript(_SCHEMA)
        yield con
        con.commit()
    finally:
        con.close()


def criar(inicial: float = 100_000.0, zerar: bool = False) -> None:
    with _con() as con:
        if zerar:
            for t in ("conta", "ideias", "posicoes", "ordens", "patrimonio"):
                con.execute(f"DELETE FROM {t}")      # noqa: S608 (nomes fixos)
        if not con.execute("SELECT 1 FROM conta").fetchone():
            con.execute("INSERT INTO conta VALUES (1, ?, ?, ?)", (inicial, inicial, time.time()))


def conta() -> dict:
    criar()
    with _con() as con:
        return dict(con.execute("SELECT * FROM conta").fetchone())


def _custos(classe: str, valor: float) -> float:
    return round(valor * CUSTO.get(classe, CUSTO_B3), 2)


def _escorregar(preco: float, lado: str) -> float:
    return preco * (1 + ESCORREGAO) if lado == "compra" else preco * (1 - ESCORREGAO)


def preco_atual(ticker: str, posicao: dict | None = None) -> float | None:
    try:
        return dados.cotacao(ticker)["preco"]
    except dados.SemDados:
        try:
            return dados.historico(ticker)[-1]["c"]
        except dados.SemDados:
            return (posicao or {}).get("ultimo") or (posicao or {}).get("preco")


# ── leitura ───────────────────────────────────────────────────────────────────
def posicoes(abertas: bool = True) -> list[dict]:
    with _con() as con:
        q = "SELECT * FROM posicoes WHERE status = 'aberta' ORDER BY aberta_em" if abertas else \
            "SELECT * FROM posicoes WHERE status != 'aberta' ORDER BY fechada_em DESC LIMIT 200"
        return [dict(x) for x in con.execute(q)]


def pendentes() -> list[dict]:
    with _con() as con:
        return [dict(x) for x in con.execute("SELECT * FROM ordens WHERE status = 'pendente' ORDER BY criada_em")]


def ordens(limite: int = 100) -> list[dict]:
    with _con() as con:
        return [dict(x) for x in con.execute("SELECT * FROM ordens ORDER BY id DESC LIMIT ?", (limite,))]


def ideias(limite: int = 60) -> list[dict]:
    with _con() as con:
        out = []
        for x in con.execute("SELECT * FROM ideias ORDER BY id DESC LIMIT ?", (limite,)):
            d = dict(x)
            for k in ("analistas", "motivos"):
                try:
                    d[k] = json.loads(d[k] or "[]")
                except ValueError:
                    d[k] = []
            out.append(d)
        return out


def estado(marcar: bool = False) -> dict:
    """Foto da carteira: caixa, posições marcadas a mercado, patrimônio e resultado do mês."""
    c = conta()
    pos = []
    for p in posicoes():
        ultimo = preco_atual(p["ticker"], p) if marcar else (p.get("ultimo") or p["preco"])
        valor = p["qtd"] * ultimo
        pos.append({**p, "ultimo": ultimo, "valor": round(valor, 2),
                    "resultado_pct": round((ultimo / p["preco"] - 1) * 100, 2),
                    "resultado_rs": round((ultimo - p["preco"]) * p["qtd"], 2)})
        if marcar:
            with _con() as con:
                con.execute("UPDATE posicoes SET ultimo=?, ultimo_em=? WHERE id=?", (ultimo, time.time(), p["id"]))
    pend = [{**o, "valor": round(o["qtd"] * o["limite"], 2)} for o in pendentes()]
    investido = sum(x["valor"] for x in pos)
    total = c["caixa"] + investido
    inicio_mes = dt.date.today().replace(day=1)
    with _con() as con:
        ref = con.execute("SELECT total FROM patrimonio WHERE dia < ? ORDER BY dia DESC LIMIT 1",
                          (inicio_mes.isoformat(),)).fetchone()
    base_mes = ref["total"] if ref else c["inicial"]
    return {"inicial": c["inicial"], "caixa": round(c["caixa"], 2), "investido": round(investido, 2),
            "patrimonio": round(total, 2), "resultado_pct": round((total / c["inicial"] - 1) * 100, 2),
            "resultado_mes_pct": round((total / base_mes - 1) * 100, 2), "posicoes": pos, "pendentes": pend,
            "criada_em": c["criada_em"]}


def registrar_ideia(rodada: str, p: dict, veredito: dict) -> int:
    with _con() as con:
        cur = con.execute(
            "INSERT INTO ideias (criada_em, rodada, ticker, classe, acao, entrada, stop, alvo, tese, contra, confianca, "
            "analistas, veredito, motivos, qtd, situacao) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (time.time(), rodada, p["ticker"], p["classe"], p.get("acao", "comprar"), p.get("entrada"), p.get("stop"),
             p.get("alvo"), p.get("tese", "")[:2000], p.get("contra", "")[:1500], p.get("confianca", ""),
             json.dumps(p.get("analistas") or {}, ensure_ascii=False)[:4000],
             "aprovada" if veredito["ok"] else "vetada", json.dumps(veredito["motivos"], ensure_ascii=False),
             veredito.get("qtd", 0), "aguardando" if veredito["ok"] else "vetada"))
        return cur.lastrowid


# ── ordens simuladas ──────────────────────────────────────────────────────────
def _dias_uteis_a_frente(n: int, de: dt.date | None = None) -> float:
    d = de or dt.date.today()
    while n > 0:
        d += dt.timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return dt.datetime.combine(d, dt.time(18, 0)).timestamp()


def enviar_compra(ideia_id: int, p: dict, qtd: float) -> int:
    validade = 3 if p["classe"] == "cripto" else VALIDADE_PREGOES
    with _con() as con:
        cur = con.execute(
            "INSERT INTO ordens (criada_em, ticker, classe, lado, qtd, limite, stop, alvo, ideia_id, motivo, vence_em) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (time.time(), p["ticker"], p["classe"], "compra", qtd, p["entrada"], p["stop"], p["alvo"], ideia_id,
             "entrada", _dias_uteis_a_frente(validade)))
        con.execute("UPDATE ideias SET situacao='ordem enviada' WHERE id=?", (ideia_id,))
        return cur.lastrowid


def _executar_compra(con, o: dict, preco_mercado: float) -> None:
    preco = round(_escorregar(min(preco_mercado, o["limite"] * 1.005), "compra"), 6)
    valor = preco * o["qtd"]
    custos = _custos(o["classe"], valor)
    caixa = con.execute("SELECT caixa FROM conta").fetchone()["caixa"]
    if valor + custos > caixa:
        con.execute("UPDATE ordens SET status='cancelada', motivo='sem caixa' WHERE id=?", (o["id"],))
        return
    agora = time.time()
    cur = con.execute(
        "INSERT INTO posicoes (ticker, classe, qtd, preco, stop, alvo, stop_inicial, aberta_em, ideia_id, tese, ultimo, ultimo_em) "
        "VALUES (?,?,?,?,?,?,?,?,?,(SELECT tese FROM ideias WHERE id=?),?,?)",
        (o["ticker"], o["classe"], o["qtd"], preco, o["stop"], o["alvo"], o["stop"], agora, o["ideia_id"], o["ideia_id"],
         preco_mercado, agora))
    con.execute("UPDATE conta SET caixa = caixa - ?", (valor + custos,))
    con.execute("UPDATE ordens SET status='executada', executada_em=?, preco=?, custos=?, posicao_id=? WHERE id=?",
                (agora, preco, custos, cur.lastrowid, o["id"]))
    con.execute("UPDATE ideias SET situacao='na carteira' WHERE id=?", (o["ideia_id"],))


def fechar(posicao_id: int, preco_mercado: float, motivo: str, escorregar: bool = True) -> dict | None:
    with _con() as con:
        p = con.execute("SELECT * FROM posicoes WHERE id=? AND status='aberta'", (posicao_id,)).fetchone()
        if not p:
            return None
        p = dict(p)
        preco = round(_escorregar(preco_mercado, "venda") if escorregar else preco_mercado, 6)
        valor = preco * p["qtd"]
        custos = _custos(p["classe"], valor)
        resultado = round(valor - custos - p["preco"] * p["qtd"] - _custos(p["classe"], p["preco"] * p["qtd"]), 2)
        agora = time.time()
        con.execute("UPDATE posicoes SET status='fechada', fechada_em=?, preco_saida=?, motivo_saida=?, resultado=?, "
                    "ultimo=? WHERE id=?", (agora, preco, motivo, resultado, preco, posicao_id))
        con.execute("UPDATE conta SET caixa = caixa + ?", (valor - custos,))
        con.execute("INSERT INTO ordens (criada_em, ticker, classe, lado, qtd, limite, posicao_id, status, executada_em, "
                    "preco, custos, motivo) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (agora, p["ticker"], p["classe"], "venda", p["qtd"], preco_mercado, posicao_id, "executada", agora,
                     preco, custos, motivo))
        return {**p, "preco_saida": preco, "resultado": resultado, "motivo_saida": motivo}


def ajustar(posicao_id: int, stop: float | None = None, alvo: float | None = None) -> str:
    """Stop só sobe (nunca aumenta o risco); alvo pode mudar."""
    with _con() as con:
        p = con.execute("SELECT * FROM posicoes WHERE id=? AND status='aberta'", (posicao_id,)).fetchone()
        if not p:
            return "posição não encontrada"
        msgs = []
        if stop and stop > p["stop"]:
            ref = p["ultimo"] or p["preco"]
            if stop >= ref:
                msgs.append(f"stop {stop:.2f} acima do preço atual: ignorado")
            else:
                con.execute("UPDATE posicoes SET stop=? WHERE id=?", (stop, posicao_id))
                msgs.append(f"stop subiu para {stop:.2f}")
        elif stop and stop < p["stop"]:
            msgs.append("stop não desce: ignorado")
        if alvo and alvo > (p["ultimo"] or p["preco"]):
            con.execute("UPDATE posicoes SET alvo=? WHERE id=?", (alvo, posicao_id))
            msgs.append(f"alvo {alvo:.2f}")
        return "; ".join(msgs) or "sem mudança"


def _mercado_aberto(classe: str, agora: dt.datetime | None = None) -> bool:
    if classe == "cripto":
        return True
    agora = agora or dt.datetime.now()
    return agora.weekday() < 5 and dt.time(10, 0) <= agora.time() <= dt.time(18, 0)


def conferir(barras_do_dia: bool = False) -> list[str]:
    """Executa ordens pendentes e confere stops e alvos. Devolve o que aconteceu (para o mural)."""
    eventos = []
    agora = time.time()
    for o in pendentes():
        if o["vence_em"] and agora > o["vence_em"]:
            with _con() as con:
                con.execute("UPDATE ordens SET status='vencida' WHERE id=?", (o["id"],))
                con.execute("UPDATE ideias SET situacao='não executou' WHERE id=?", (o["ideia_id"],))
            eventos.append(f"Ordem de {o['ticker']} venceu sem chegar a {o['limite']:.2f}")
            continue
        if not _mercado_aberto(o["classe"]) and not barras_do_dia:
            continue
        preco = preco_atual(o["ticker"])
        minima = preco
        if barras_do_dia:
            try:
                b = dados.historico(o["ticker"])[-1]
                if b["t"] >= o["criada_em"] - 86400:
                    minima = min(preco or b["l"], b["l"])
            except dados.SemDados:
                pass
        if preco and minima and minima <= o["limite"]:
            with _con() as con:
                _executar_compra(con, o, min(preco, o["limite"]))
            eventos.append(f"Comprou {o['qtd']:g} {o['ticker']} perto de {o['limite']:.2f} (simulado)")
    for p in posicoes():
        if not _mercado_aberto(p["classe"]) and not barras_do_dia:
            continue
        preco = preco_atual(p["ticker"], p)
        if not preco:
            continue
        minima = maxima = preco
        abertura = None
        if barras_do_dia:
            try:
                b = dados.historico(p["ticker"])[-1]
                if b["t"] >= p["aberta_em"] - 86400:
                    minima, maxima, abertura = min(minima, b["l"]), max(maxima, b["h"]), b["o"]
            except dados.SemDados:
                pass
        with _con() as con:
            con.execute("UPDATE posicoes SET ultimo=?, ultimo_em=? WHERE id=?", (preco, time.time(), p["id"]))
        if minima <= p["stop"]:
            saida = min(p["stop"], abertura) if abertura and abertura < p["stop"] else p["stop"]
            r = fechar(p["id"], min(saida, preco) if preco < p["stop"] else saida, "stop")
            if r:
                eventos.append(f"Stop em {p['ticker']}: saiu a {r['preco_saida']:.2f} (R$ {r['resultado']:+,.2f})")
        elif p["alvo"] and maxima >= p["alvo"]:
            r = fechar(p["id"], max(p["alvo"], preco), "alvo")
            if r:
                eventos.append(f"Alvo em {p['ticker']}: saiu a {r['preco_saida']:.2f} (R$ {r['resultado']:+,.2f})")
    return eventos


def fotografar() -> dict:
    """Patrimônio do dia (para a curva e para o resultado do mês)."""
    e = estado()
    with _con() as con:
        con.execute("INSERT OR REPLACE INTO patrimonio VALUES (?,?,?,?)",
                    (dt.date.today().isoformat(), e["patrimonio"], e["caixa"], e["investido"]))
    return e


def curva() -> list[dict]:
    with _con() as con:
        return [dict(x) for x in con.execute("SELECT * FROM patrimonio ORDER BY dia")]


def estatisticas() -> dict:
    fechadas = posicoes(abertas=False)
    ganhos = [p["resultado"] for p in fechadas if (p["resultado"] or 0) > 0]
    perdas = [p["resultado"] for p in fechadas if (p["resultado"] or 0) <= 0]
    n = len(fechadas)
    return {"operacoes": n, "acertos": len(ganhos), "taxa_acerto": round(len(ganhos) / n * 100, 1) if n else None,
            "ganho_medio": round(sum(ganhos) / len(ganhos), 2) if ganhos else None,
            "perda_media": round(sum(perdas) / len(perdas), 2) if perdas else None,
            "fator_lucro": round(sum(ganhos) / abs(sum(perdas)), 2) if perdas and sum(perdas) else None,
            "resultado": round(sum(p["resultado"] or 0 for p in fechadas), 2)}

"""Day trade de cripto SIMULADO, com preço em tempo real da Binance (API pública, grátis, 24 h).

Quem faz o quê:
- Robô (código, a cada 15 s): lê as velas de 1 e 5 minutos, procura entradas pelas estratégias ligadas,
  calcula o tamanho pelo risco, e confere stop, alvo, stop no zero-a-zero e saída por tempo. Zera tudo
  no fim da sessão. Nada de alavancagem nem venda a descoberto: só compra à vista.
- Gestor de risco (código): risco por operação, perda máxima do dia (bateu, o robô para até amanhã),
  máximo de operações por dia e de posições ao mesmo tempo.
- Analistas (Claude, UMA vez por dia, no começo da sessão): leem o teste das estratégias nos últimos
  dias e o resultado de ontem, escrevem a revisão e ajustam os parâmetros de hoje dentro de limites
  fixos. Eles não apertam o botão: decidir a cada minuto é trabalho do robô.

Nenhuma ordem vai para corretora: o dinheiro é fictício; os preços são reais.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
from contextlib import contextmanager

from haizen.trade import dados, indicadores

TAXA = 0.0010            # Binance à vista: 0,10% por lado
ESCORREGAO = 0.0003      # 0,03% contra você em cada execução
INTERVALO = 15           # segundos entre passos do robô

PADRAO = {
    "ativo": False, "pares": ["BTCBRL", "ETHBRL", "SOLBRL"], "inicio": "08:00", "fim": "23:00",
    "modo": "aprovar",             # aprovar: cada entrada vira boleta e espera o seu SIM · automatico: o robô executa
    "validade_boleta": 4,          # minutos para você responder (o preço anda)
    "whatsapp": False,             # avisar cada boleta no seu WhatsApp
    "capital_inicial": 10_000.0,
    "risco_por_operacao": 0.5,     # % do patrimônio perdido se o stop for atingido
    "perda_max_dia": 2.0,          # % do patrimônio no dia: bateu, robô para até amanhã
    "max_operacoes_dia": 8,
    "max_posicoes": 2,
    "max_por_posicao": 50.0,       # % do patrimônio numa posição
    "minutos_max": 120,            # saída por tempo
    "max_perdas_seguidas": 3,      # um trader que perde 3 seguidas para até amanhã
    "plano_ia": True,              # analistas fazem o plano e a revisão no começo da sessão
    "estrategias": {
        "rompimento": {"ligada": True, "janela": 12, "k_atr": 1.5, "rr": 2.0, "volume": 1.5},
        "vwap": {"ligada": True, "toque": 0.15, "k_atr": 0.6, "rr": 1.8},
    },
    "por_par": {},                 # ajustes do plano de hoje: {"BTCBRL": {"rompimento": {...}}}
    "plano_dia": "", "plano_texto": "",
}
# o que os analistas podem mexer, e até onde
LIMITES = {
    "rompimento": {"janela": (6, 36), "k_atr": (1.0, 3.0), "rr": (1.2, 3.5), "volume": (1.0, 3.0)},
    "vwap": {"toque": (0.05, 0.5), "k_atr": (0.3, 1.5), "rr": (1.2, 3.0)},
}
NOMES = {"rompimento": "Rompimento da máxima de 1 h com volume", "vwap": "Recuo até a VWAP em tendência de alta"}
# Cada estratégia é um trader na mesa de operações, com placar e humor próprios
TRADERS = {"rompimento": {"nome": "Rafa", "titulo": "Trader de rompimento", "cor": "#E86FA8"},
           "vwap": {"nome": "Vivi", "titulo": "Trader da VWAP", "cor": "#58C6FF"}}
HUMOR_RISCO = {"confiante": 1.0, "normal": 1.0, "alerta": 0.5, "perigo": 0.0}   # nunca aumenta depois de ganhar
ESTADO = {"rodando": False, "ultimo_passo": 0.0, "erro": "", "eventos": [], "precos": {}, "planejando": False}
_TRAVA = threading.Lock()


# ── config ────────────────────────────────────────────────────────────────────
def _arq():
    return dados.pasta() / "daytrade.json"


def config() -> dict:
    try:
        salvo = json.loads(_arq().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        salvo = {}
    c = {**PADRAO, **salvo}
    c["estrategias"] = {k: {**v, **(salvo.get("estrategias") or {}).get(k, {})} for k, v in PADRAO["estrategias"].items()}
    return c


def _gravar_config(c: dict) -> None:
    _arq().write_text(json.dumps(c, ensure_ascii=False, indent=1), encoding="utf-8")


def salvar_config(novo: dict) -> dict:
    c = config()
    for k in ("ativo", "plano_ia", "whatsapp"):
        if k in novo:
            c[k] = bool(novo[k])
    if novo.get("modo") in ("aprovar", "automatico"):
        c["modo"] = novo["modo"]
    if "validade_boleta" in novo and novo["validade_boleta"] not in (None, ""):
        c["validade_boleta"] = max(1, min(15, float(novo["validade_boleta"])))
    for k in ("inicio", "fim"):
        if k in novo and len(str(novo[k])) == 5 and str(novo[k])[2] == ":":
            c[k] = str(novo[k])
    lim = {"risco_por_operacao": (0.1, 2.0), "perda_max_dia": (0.5, 6.0), "max_operacoes_dia": (1, 30),
           "max_posicoes": (1, 5), "max_por_posicao": (10, 100), "minutos_max": (15, 480), "max_perdas_seguidas": (1, 10)}
    for k, (a, b) in lim.items():
        if k in novo and novo[k] not in (None, ""):
            c[k] = max(a, min(b, float(novo[k])))
    if "pares" in novo:
        pares = [p.strip().upper() for p in (novo["pares"] if isinstance(novo["pares"], list) else str(novo["pares"]).replace(";", ",").split(","))]
        c["pares"] = [p for p in dict.fromkeys(pares) if p.isalnum() and p.endswith("BRL") and 6 <= len(p) <= 10][:6] or c["pares"]
    for nome, v in (novo.get("estrategias") or {}).items():
        if nome in c["estrategias"]:
            if "ligada" in v:
                c["estrategias"][nome]["ligada"] = bool(v["ligada"])
            for k, (a, b) in LIMITES[nome].items():
                if k in v and v[k] not in (None, ""):
                    c["estrategias"][nome][k] = max(a, min(b, float(v[k])))
    _gravar_config(c)
    return c


def params(c: dict, par: str, estrategia: str) -> dict:
    return {**c["estrategias"][estrategia], **((c.get("por_par") or {}).get(par, {}).get(estrategia) or {})}


# ── dados ─────────────────────────────────────────────────────────────────────
def velas(par: str, intervalo: str = "5m", limite: int = 288, fim_ms: int | None = None) -> list[dict]:
    q = {"symbol": par, "interval": intervalo, "limit": limite}
    if fim_ms:
        q["endTime"] = fim_ms
    try:
        linhas = dados._get(f"{dados.BINANCE}/klines?{urllib.parse.urlencode(q)}", timeout=10)
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        raise dados.SemDados(f"Binance fora do ar ({e})") from None
    agora = time.time() * 1000
    return [{"t": int(l[0]) // 1000, "o": float(l[1]), "h": float(l[2]), "l": float(l[3]), "c": float(l[4]),
             "v": float(l[7]), "fechada": int(l[6]) < agora} for l in linhas]


def _atr(vs: list[dict], n: int = 14) -> float | None:
    return indicadores.atr(vs, n)


def _vwap(vs: list[dict]) -> float | None:
    pv = sum((v["h"] + v["l"] + v["c"]) / 3 * v["v"] for v in vs)
    vol = sum(v["v"] for v in vs)
    return pv / vol if vol else None


def inicio_sessao(c: dict, quando: dt.datetime) -> dt.datetime:
    h, m = map(int, c["inicio"].split(":"))
    return quando.replace(hour=h, minute=m, second=0, microsecond=0)


def _ts_br(quando: dt.datetime) -> float:
    from zoneinfo import ZoneInfo
    return quando.replace(tzinfo=ZoneInfo("America/Sao_Paulo")).timestamp()


def na_sessao(c: dict, quando: dt.datetime | None = None) -> bool:
    quando = quando or dados.agora()
    return c["inicio"] <= quando.strftime("%H:%M") < c["fim"]


# ── estratégias (só sinais de compra) ─────────────────────────────────────────
def sinal(par: str, vs: list[dict], c: dict, desde_ts: float) -> dict | None:
    """vs: velas de 5 min FECHADAS (a última é a que acabou de fechar)."""
    if len(vs) < 60:
        return None
    fech = [v["c"] for v in vs]
    e20, e50 = indicadores.mme(fech, 20)[-1], indicadores.mme(fech, 50)[-1]
    a = _atr(vs)
    if not a:
        return None
    ult, ant = vs[-1], vs[-2]
    sessao = [v for v in vs if v["t"] >= desde_ts] or vs[-12:]
    vw = _vwap(sessao)
    for nome in ("rompimento", "vwap"):
        p = params(c, par, nome)
        if not p.get("ligada"):
            continue
        if nome == "rompimento":
            n = int(p["janela"])
            topo = max(v["h"] for v in vs[-n - 1:-1])
            vol_med = sum(v["v"] for v in vs[-21:-1]) / 20
            if ult["c"] > topo and ult["c"] > e50 and ult["v"] >= p["volume"] * vol_med and ant["c"] <= topo:
                stop = ult["c"] - p["k_atr"] * a
                return {"estrategia": nome, "entrada": ult["c"], "stop": stop, "alvo": ult["c"] + p["rr"] * (ult["c"] - stop),
                        "motivo": f"rompeu a máxima de {n * 5} min ({topo:.2f}) com volume {ult['v'] / vol_med:.1f}x"}
        if nome == "vwap" and vw:
            perto = ant["l"] <= vw * (1 + p["toque"] / 100)
            if e20 > e50 and ult["c"] > vw and perto and ult["c"] > ant["h"]:
                stop = min(ant["l"], ult["l"], vw - p["k_atr"] * a)
                if ult["c"] - stop <= 0:
                    continue
                return {"estrategia": nome, "entrada": ult["c"], "stop": stop, "alvo": ult["c"] + p["rr"] * (ult["c"] - stop),
                        "motivo": f"tocou a VWAP ({vw:.2f}) em tendência de alta e virou para cima"}
    return None


def humor(estrategia: str, c: dict | None = None, dia: str | None = None) -> dict:
    """Como o trader está hoje, pelo placar dele: perigo (parou), alerta (arrisca metade), normal, confiante.
    Confiante não arrisca mais que o normal: aumentar a mão depois de ganhar é como se perde tudo."""
    c = c or config()
    ops = [o for o in reversed(operacoes_do_dia(dia)) if o["estrategia"] == estrategia and o["status"] == "fechada"]
    vit = sum(1 for o in ops if (o["resultado"] or 0) > 0)
    der = len(ops) - vit
    seguidas = 0
    for o in reversed(ops):
        if (o["resultado"] or 0) > 0:
            break
        seguidas += 1
    ganhas = 0
    for o in reversed(ops):
        if (o["resultado"] or 0) <= 0:
            break
        ganhas += 1
    resultado = round(sum(o["resultado"] or 0 for o in ops), 2)
    if seguidas >= c["max_perdas_seguidas"]:
        h, por = "perigo", f"{seguidas} perdas seguidas: parou por hoje"
    elif seguidas >= 2 or (seguidas == 1 and resultado < 0):
        h, por = "alerta", "perdeu a última: arrisca metade"
    elif ganhas >= 2:
        h, por = "confiante", f"{ganhas} vitórias seguidas (o risco continua o mesmo)"
    else:
        h, por = "normal", ""
    return {"humor": h, "motivo": por, "vitorias": vit, "derrotas": der, "resultado": resultado, "fator": HUMOR_RISCO[h]}


def tamanho(s: dict, patrimonio: float, caixa: float, c: dict) -> float:
    risco = patrimonio * c["risco_por_operacao"] / 100 * humor(s.get("estrategia", ""), c)["fator"] \
        if s.get("estrategia") in TRADERS else patrimonio * c["risco_por_operacao"] / 100
    qtd = risco / max(s["entrada"] - s["stop"], 1e-12)
    qtd = min(qtd, patrimonio * c["max_por_posicao"] / 100 / s["entrada"], caixa * 0.98 / s["entrada"])
    return math.floor(qtd * 1e6) / 1e6


# ── carteira do day trade ─────────────────────────────────────────────────────
_SCHEMA = """
CREATE TABLE IF NOT EXISTS conta (id INTEGER PRIMARY KEY CHECK (id = 1), inicial REAL, caixa REAL, criada_em REAL);
CREATE TABLE IF NOT EXISTS operacoes (
  id INTEGER PRIMARY KEY AUTOINCREMENT, dia TEXT, par TEXT, estrategia TEXT, motivo TEXT, entrada_em REAL,
  preco_entrada REAL, qtd REAL, stop REAL, stop_inicial REAL, alvo REAL, status TEXT DEFAULT 'aberta',
  saida_em REAL, preco_saida REAL, motivo_saida TEXT, resultado REAL, custos REAL, r REAL, maxima REAL,
  prob_alvo REAL, boleta_id INTEGER);
CREATE TABLE IF NOT EXISTS boletas (
  id INTEGER PRIMARY KEY AUTOINCREMENT, criada_em REAL, vence_em REAL, par TEXT, estrategia TEXT, motivo TEXT,
  entrada REAL, stop REAL, alvo REAL, qtd REAL, prob_alvo REAL, prob_stop REAL, prob_nenhum REAL, simulacoes INTEGER,
  status TEXT DEFAULT 'pendente', resposta TEXT DEFAULT '', operacao_id INTEGER);
CREATE TABLE IF NOT EXISTS dias (dia TEXT PRIMARY KEY, inicio REAL, fim REAL, resultado REAL, operacoes INTEGER,
  travado INTEGER DEFAULT 0, revisao TEXT DEFAULT '');
"""


@contextmanager
def _con():
    con = sqlite3.connect(dados.pasta() / "daytrade.db", timeout=30)
    con.row_factory = sqlite3.Row
    try:
        con.executescript(_SCHEMA)
        yield con
        con.commit()
    finally:
        con.close()


def criar(inicial: float | None = None, zerar: bool = False) -> None:
    inicial = float(inicial or config()["capital_inicial"])
    with _con() as con:
        if zerar:
            for t in ("conta", "operacoes", "dias", "boletas"):
                con.execute(f"DELETE FROM {t}")      # noqa: S608 (nomes fixos)
        if not con.execute("SELECT 1 FROM conta").fetchone():
            con.execute("INSERT INTO conta VALUES (1, ?, ?, ?)", (inicial, inicial, time.time()))


def _hoje() -> str:
    return dados.agora().date().isoformat()


def abertas() -> list[dict]:
    with _con() as con:
        return [dict(x) for x in con.execute("SELECT * FROM operacoes WHERE status='aberta' ORDER BY id")]


def operacoes_do_dia(dia: str | None = None) -> list[dict]:
    with _con() as con:
        return [dict(x) for x in con.execute("SELECT * FROM operacoes WHERE dia=? ORDER BY id DESC", (dia or _hoje(),))]


def estado(precos: dict | None = None) -> dict:
    criar()
    precos = precos or ESTADO["precos"]
    with _con() as con:
        conta = dict(con.execute("SELECT * FROM conta").fetchone())
        inicio = con.execute("SELECT inicio FROM dias WHERE dia=?", (_hoje(),)).fetchone()
    pos = []
    for o in abertas():
        ult = precos.get(o["par"], o["preco_entrada"])
        pos.append({**o, "ultimo": ult, "valor": o["qtd"] * ult,
                    "resultado_rs": round((ult - o["preco_entrada"]) * o["qtd"], 2),
                    "resultado_pct": round((ult / o["preco_entrada"] - 1) * 100, 3)})
    patrimonio = conta["caixa"] + sum(p["valor"] for p in pos)
    base_dia = inicio["inicio"] if inicio and inicio["inicio"] else patrimonio
    ops = operacoes_do_dia()
    return {"inicial": conta["inicial"], "caixa": round(conta["caixa"], 2), "patrimonio": round(patrimonio, 2),
            "resultado_pct": round((patrimonio / conta["inicial"] - 1) * 100, 2),
            "dia_rs": round(patrimonio - base_dia, 2), "dia_pct": round((patrimonio / base_dia - 1) * 100, 3) if base_dia else 0,
            "posicoes": pos, "operacoes_hoje": len(ops), "travado": _travado()}


def _travado() -> bool:
    with _con() as con:
        r = con.execute("SELECT travado FROM dias WHERE dia=?", (_hoje(),)).fetchone()
    return bool(r and r["travado"])


def _abrir_dia(patrimonio: float) -> None:
    with _con() as con:
        con.execute("INSERT OR IGNORE INTO dias (dia, inicio) VALUES (?, ?)", (_hoje(), patrimonio))


def _executar_compra(par: str, s: dict, qtd: float, prob_alvo: float | None = None, boleta_id: int | None = None) -> dict:
    preco = s["entrada"] * (1 + ESCORREGAO)
    valor = preco * qtd
    custo = valor * TAXA
    with _con() as con:
        con.execute("UPDATE conta SET caixa = caixa - ?", (valor + custo,))
        cur = con.execute(
            "INSERT INTO operacoes (dia, par, estrategia, motivo, entrada_em, preco_entrada, qtd, stop, stop_inicial, alvo, "
            "custos, maxima, prob_alvo, boleta_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (_hoje(), par, s["estrategia"], s["motivo"], time.time(), preco, qtd, s["stop"], s["stop"], s["alvo"], custo, preco,
             prob_alvo, boleta_id))
        return {"id": cur.lastrowid, "preco": preco}


def fechar(oid: int, preco_mercado: float, motivo: str) -> dict | None:
    with _con() as con:
        o = con.execute("SELECT * FROM operacoes WHERE id=? AND status='aberta'", (oid,)).fetchone()
        if not o:
            return None
        o = dict(o)
        preco = preco_mercado * (1 - ESCORREGAO)
        valor = preco * o["qtd"]
        custo = valor * TAXA
        resultado = valor - custo - o["preco_entrada"] * o["qtd"] - o["custos"]
        risco = (o["preco_entrada"] - o["stop_inicial"]) * o["qtd"]
        con.execute("UPDATE conta SET caixa = caixa + ?", (valor - custo,))
        con.execute("UPDATE operacoes SET status='fechada', saida_em=?, preco_saida=?, motivo_saida=?, resultado=?, "
                    "custos=custos+?, r=? WHERE id=?",
                    (time.time(), preco, motivo, round(resultado, 2), custo, round(resultado / risco, 2) if risco > 0 else None, oid))
        return {**o, "preco_saida": preco, "resultado": round(resultado, 2), "motivo_saida": motivo}


def _evento(texto: str) -> None:
    ESTADO["eventos"] = [{"quando": time.time(), "texto": texto}, *ESTADO["eventos"]][:60]


# ── máquina do tempo ──────────────────────────────────────────────────────────
def historico_60d(par: str) -> list[dict]:
    """Velas de 5 min dos últimos 60 dias (uma busca por dia por par, guardada em disco)."""
    nome = f"dt_hist_{par}.json"
    c = dados._ler(nome, {})
    if c.get("dia") == _hoje() and c.get("velas"):
        return [{"o": o, "h": h, "l": l, "c": cc} for o, h, l, cc in c["velas"]]
    vs = historico_5m(par, 60)
    dados._gravar(nome, {"dia": _hoje(), "velas": [[v["o"], v["h"], v["l"], v["c"]] for v in vs]})
    return vs


def maquina_do_tempo(entrada: float, stop: float, alvo: float, hist: list[dict], minutos: int = 120,
                     n: int = 10_000, bloco: int = 6, semente: int | None = None) -> dict:
    """Repete a operação n vezes com caminhos montados de pedaços reais do histórico (blocos de velas
    seguidas, para manter a volatilidade de verdade). Conta quem vem primeiro: alvo, stop ou nenhum
    até o tempo máximo. Vela que toca os dois conta como stop (conservador). Não é previsão."""
    import random
    rnd = random.Random(semente)
    moves = [(v["h"] / v["o"], v["l"] / v["o"], v["c"] / v["o"]) for v in hist if v.get("o")]
    passos = max(1, int(minutos // 5))
    if len(moves) < bloco * 10:
        return {"alvo": None, "stop": None, "nenhum": None, "simulacoes": 0}
    a = s_ = 0
    sup, inf = alvo / entrada, stop / entrada
    ultimo = len(moves) - bloco
    for _ in range(n):
        p, k, res = 1.0, 0, 0
        while k < passos and not res:
            i = rnd.randint(0, ultimo)
            for h, l, c in moves[i:i + bloco]:
                if p * l <= inf:
                    res = -1
                    break
                if p * h >= sup:
                    res = 1
                    break
                p *= c
                k += 1
                if k >= passos:
                    break
        if res == 1:
            a += 1
        elif res == -1:
            s_ += 1
    return {"alvo": round(a / n * 100, 1), "stop": round(s_ / n * 100, 1), "nenhum": round((n - a - s_) / n * 100, 1),
            "simulacoes": n}


def _simular(par: str, s: dict, c: dict) -> dict:
    try:
        return maquina_do_tempo(s["entrada"], s["stop"], s["alvo"], historico_60d(par), int(c["minutos_max"]))
    except dados.SemDados:
        return {"alvo": None, "stop": None, "nenhum": None, "simulacoes": 0}


# ── boletas (modo com sua aprovação) ──────────────────────────────────────────
def boletas(pendentes: bool = False, limite: int = 30) -> list[dict]:
    with _con() as con:
        q = "SELECT * FROM boletas WHERE status='pendente' ORDER BY id" if pendentes else "SELECT * FROM boletas ORDER BY id DESC LIMIT ?"
        return [dict(x) for x in (con.execute(q) if pendentes else con.execute(q, (limite,)))]


def _criar_boleta(par: str, s: dict, qtd: float, mt: dict, c: dict) -> dict:
    agora = time.time()
    with _con() as con:
        cur = con.execute(
            "INSERT INTO boletas (criada_em, vence_em, par, estrategia, motivo, entrada, stop, alvo, qtd, prob_alvo, prob_stop, "
            "prob_nenhum, simulacoes) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (agora, agora + c["validade_boleta"] * 60, par, s["estrategia"], s["motivo"], s["entrada"], s["stop"], s["alvo"],
             qtd, mt["alvo"], mt["stop"], mt["nenhum"], mt["simulacoes"]))
        b = dict(con.execute("SELECT * FROM boletas WHERE id=?", (cur.lastrowid,)).fetchone())
    _avisar_boleta(b, c)
    return b


def _texto_prob(b: dict) -> str:
    if b.get("prob_alvo") is None:
        return "máquina do tempo sem histórico"
    return f"em {b['simulacoes']:,} simulações: alvo {b['prob_alvo']:.0f}% · stop {b['prob_stop']:.0f}% · nenhum {b['prob_nenhum']:.0f}%".replace(",", ".")


def _avisar_boleta(b: dict, c: dict) -> None:
    titulo = f"Day trade: comprar {b['par']}?"
    texto = (f"{b['qtd']:g} a {b['entrada']:.2f} · stop {b['stop']:.2f} · alvo {b['alvo']:.2f}\n{b['motivo']}\n"
             f"{_texto_prob(b)}\nVale por {int(c['validade_boleta'])} min (simulado).")
    try:
        from haizen import notificar
        notificar.avisar(titulo, texto, "aprovacao", "#/daytrade")
    except Exception:  # noqa: BLE001
        pass
    if c.get("whatsapp"):
        try:
            import os
            from haizen import vigia
            url = os.environ.get("HAIZEN_URL_PUBLICA", "").rstrip("/")
            vigia._whatsapp(f"📈 Atlas · {titulo}\n{texto}" + (f"\nAprovar: {url}/#/daytrade" if url else ""))
        except Exception as e:  # noqa: BLE001
            print(f"[Day trade] WhatsApp: {e}")


def responder_boleta(bid: int, sim: bool) -> dict:
    """Seu SIM ou NÃO. No SIM confere se o preço ainda está perto da entrada antes de executar."""
    with _con() as con:
        b = con.execute("SELECT * FROM boletas WHERE id=?", (int(bid),)).fetchone()
    if not b:
        raise KeyError("boleta não encontrada")
    b = dict(b)
    if b["status"] != "pendente":
        raise ValueError(f"esta boleta já está {b['status']}")
    if time.time() > b["vence_em"]:
        _status_boleta(bid, "vencida", "passou do prazo")
        raise ValueError("a boleta venceu: o preço já andou desde o sinal")
    if not sim:
        _status_boleta(bid, "recusada", "você disse não")
        _evento(f"{b['par']}: boleta {bid} recusada por você")
        return {**b, "status": "recusada"}
    if _travado():
        _status_boleta(bid, "cancelada", "robô travado pela perda do dia")
        raise ValueError("o robô está travado pela perda máxima do dia")
    try:
        preco = velas(b["par"], "1m", 2)[-1]["c"]
    except dados.SemDados as e:
        raise ValueError(f"sem preço agora ({e}); tente de novo em instantes") from None
    if preco <= b["stop"] or preco >= b["alvo"] or abs(preco / b["entrada"] - 1) > 0.003:
        _status_boleta(bid, "cancelada", f"o preço foi para {preco:.2f}")
        raise ValueError(f"o preço já está em {preco:.2f} (entrada era {b['entrada']:.2f}): boleta cancelada")
    s = {"estrategia": b["estrategia"], "motivo": b["motivo"], "entrada": preco, "stop": b["stop"], "alvo": b["alvo"]}
    e = estado()
    qtd = min(b["qtd"], math.floor(e["caixa"] * 0.98 / preco * 1e6) / 1e6)
    ex = _executar_compra(b["par"], s, qtd, prob_alvo=b["prob_alvo"], boleta_id=bid)
    _status_boleta(bid, "executada", f"comprou {qtd:g} a {ex['preco']:.2f}", ex["id"])
    _evento(f"{b['par']}: você aprovou, comprou {qtd:g} a {ex['preco']:.2f} (simulado)")
    return {**b, "status": "executada"}


def _status_boleta(bid: int, status: str, resposta: str, op: int | None = None) -> None:
    with _con() as con:
        con.execute("UPDATE boletas SET status=?, resposta=?, operacao_id=? WHERE id=?", (status, resposta, op, int(bid)))


# ── o passo do robô ───────────────────────────────────────────────────────────
def passo(quando: dt.datetime | None = None, fonte=None) -> list[str]:
    """Um passo: atualiza preços, cuida das posições abertas e procura entradas."""
    fonte = fonte or velas
    c = config()
    quando = quando or dados.agora()
    criar()
    eventos = []
    precos, ultimas = {}, {}
    for par in dict.fromkeys([*c["pares"], *[o["par"] for o in abertas()]]):
        try:
            v5 = fonte(par, "5m", 288)
            v1 = fonte(par, "1m", 3)
        except dados.SemDados as e:
            ESTADO["erro"] = str(e)[:300]
            continue
        precos[par] = v1[-1]["c"]
        ultimas[par] = {"v5": v5, "v1": v1}
    ESTADO["precos"].update(precos)
    if precos:
        ESTADO["erro"] = ""

    # 1. posições abertas: stop, alvo, zero-a-zero, tempo, fim da sessão
    dentro = na_sessao(c, quando)
    for o in abertas():
        u = ultimas.get(o["par"])
        if not u:
            continue
        v1 = u["v1"]
        minima = min(v["l"] for v in v1[-2:])
        maxima = max(v["h"] for v in v1[-2:])
        preco = v1[-1]["c"]
        risco_un = o["preco_entrada"] - o["stop_inicial"]
        if maxima > (o["maxima"] or 0):
            with _con() as con:
                con.execute("UPDATE operacoes SET maxima=? WHERE id=?", (maxima, o["id"]))
        r = None
        if minima <= o["stop"]:
            r = fechar(o["id"], min(o["stop"], preco), "stop" if o["stop"] < o["preco_entrada"] else "stop no zero-a-zero")
        elif maxima >= o["alvo"]:
            r = fechar(o["id"], o["alvo"], "alvo")
        elif not dentro:
            r = fechar(o["id"], preco, "fim da sessão")
        elif time.time() - o["entrada_em"] > c["minutos_max"] * 60:
            r = fechar(o["id"], preco, f"tempo ({int(c['minutos_max'])} min)")
        elif maxima - o["preco_entrada"] >= risco_un and o["stop"] < o["preco_entrada"]:
            novo = o["preco_entrada"] * (1 + 2 * TAXA)            # cobre as taxas
            with _con() as con:
                con.execute("UPDATE operacoes SET stop=? WHERE id=?", (novo, o["id"]))
            eventos.append(f"{o['par']}: ganhou 1R, stop foi para o zero-a-zero")
        if r:
            eventos.append(f"{o['par']}: saiu por {r['motivo_saida']} · R$ {r['resultado']:+.2f}")

    # 2. trava do dia
    e = estado(precos)
    _abrir_dia(e["patrimonio"])
    e = estado(precos)
    if not e["travado"] and e["dia_pct"] <= -c["perda_max_dia"]:
        with _con() as con:
            con.execute("UPDATE dias SET travado=1 WHERE dia=?", (_hoje(),))
        for o in abertas():
            r = fechar(o["id"], precos.get(o["par"], o["preco_entrada"]), "perda máxima do dia")
            if r:
                eventos.append(f"{o['par']}: zerado pela perda máxima do dia · R$ {r['resultado']:+.2f}")
        eventos.append(f"Perda do dia chegou a {e['dia_pct']:.2f}%: robô parado até amanhã")
        e = estado(precos)

    # boletas sem resposta vencem (o preço anda)
    for b in boletas(pendentes=True):
        if time.time() > b["vence_em"] or not dentro or e["travado"]:
            _status_boleta(b["id"], "vencida", "sem resposta a tempo" if time.time() > b["vence_em"] else "fim da sessão ou robô travado")
            eventos.append(f"{b['par']}: boleta {b['id']} venceu sem resposta")
    pend = {b["par"] for b in boletas(pendentes=True)}

    # 3. entradas (só no fechamento de uma vela de 5 min, dentro da sessão)
    hhmm = quando.strftime("%H:%M")
    evitar = next((x for x in (c.get("evitar") or []) if c.get("plano_dia") == _hoje() and x["inicio"] <= hhmm < x["fim"]), None)
    if c["ativo"] and dentro and not e["travado"] and not evitar and e["operacoes_hoje"] < c["max_operacoes_dia"]:
        desde = inicio_sessao(c, quando)
        desde_ts = _ts_br(desde)
        for par in c["pares"]:
            if len(abertas()) + len(pend) >= c["max_posicoes"] or estado(precos)["operacoes_hoje"] >= c["max_operacoes_dia"]:
                break
            if par not in ultimas or par in pend or any(o["par"] == par for o in abertas()):
                continue
            fechadas = [v for v in ultimas[par]["v5"] if v["fechada"]]
            if not fechadas or _ja_viu(par, fechadas[-1]["t"]):
                continue
            cc = json.loads(json.dumps(c))
            for nome in TRADERS:
                if humor(nome, c)["humor"] == "perigo":
                    cc["estrategias"][nome]["ligada"] = False
                    cc.setdefault("por_par", {}).setdefault(par, {}).setdefault(nome, {})["ligada"] = False
            s = sinal(par, fechadas, cc, desde_ts)
            if not s:
                continue
            est = estado(precos)
            qtd = tamanho(s, est["patrimonio"], est["caixa"], c)
            if qtd * s["entrada"] < 20:
                eventos.append(f"{par}: sinal de {NOMES[s['estrategia']].lower()}, mas sem espaço no caixa")
                continue
            mt = _simular(par, s, c)
            if c["modo"] == "aprovar":
                b = _criar_boleta(par, s, qtd, mt, c)
                pend.add(par)
                eventos.append(f"{par}: boleta {b['id']} esperando o seu SIM · {s['motivo']} · {_texto_prob(b)}")
                continue
            ex = _executar_compra(par, s, qtd, prob_alvo=mt["alvo"])
            eventos.append(f"{par}: comprou {qtd:g} a {ex['preco']:.2f} ({s['motivo']}) · stop {s['stop']:.2f} · alvo {s['alvo']:.2f}")
    for ev in eventos:
        _evento(ev)
    ESTADO["ultimo_passo"] = time.time()
    return eventos


_VISTAS: dict[str, int] = {}


def _ja_viu(par: str, t: int) -> bool:
    """Cada vela de 5 min é avaliada uma vez por par."""
    if _VISTAS.get(par) == t:
        return True
    _VISTAS[par] = t
    return False


def zerar_tudo(motivo: str = "zerado por você") -> list[str]:
    out = []
    for o in abertas():
        r = fechar(o["id"], ESTADO["precos"].get(o["par"], o["preco_entrada"]), motivo)
        if r:
            out.append(f"{o['par']}: {motivo} · R$ {r['resultado']:+.2f}")
    for ev in out:
        _evento(ev)
    return out


# ── teste no histórico ────────────────────────────────────────────────────────
def backtest(par: str, vs: list[dict], c: dict, estrategia: str | None = None) -> dict:
    """Roda as regras nas velas de 5 min (sem olhar o futuro): uma posição por vez, mesmas taxas."""
    cc = json.loads(json.dumps(c))
    if estrategia:
        for k in cc["estrategias"]:
            cc["estrategias"][k]["ligada"] = k == estrategia
        cc["por_par"] = {par: {k: {**v, "ligada": k == estrategia} for k, v in (c.get("por_par") or {}).get(par, {}).items()}}
    rs, pos = [], None
    for i in range(60, len(vs)):
        b = vs[i]
        if pos:
            saida = None
            if b["l"] <= pos["stop"]:
                saida = min(pos["stop"], b["o"])
            elif b["h"] >= pos["alvo"]:
                saida = pos["alvo"]
            elif (b["t"] - pos["t"]) >= c["minutos_max"] * 60:
                saida = b["c"]
            if saida is not None:
                ent = pos["entrada"] * (1 + ESCORREGAO)
                sai = saida * (1 - ESCORREGAO)
                liq = (sai * (1 - TAXA) - ent * (1 + TAXA))
                rs.append(liq / (pos["entrada"] - pos["stop"]))
                pos = None
            continue
        s = sinal(par, vs[max(0, i - 299):i + 1], cc, vs[max(0, i - 60)]["t"])
        if s:
            pos = {**s, "t": b["t"]}
    ganhos = [r for r in rs if r > 0]
    return {"par": par, "estrategia": estrategia or "todas", "operacoes": len(rs),
            "acerto": round(len(ganhos) / len(rs) * 100, 1) if rs else None,
            "r_medio": round(sum(rs) / len(rs), 2) if rs else None, "r_total": round(sum(rs), 2)}


def historico_5m(par: str, dias: int = 5) -> list[dict]:
    out, fim = [], None
    for _ in range(math.ceil(dias * 288 / 1000)):
        lote = velas(par, "5m", 1000, fim)
        if not lote:
            break
        out = lote + out
        fim = lote[0]["t"] * 1000 - 1
    return [v for v in out if v["fechada"]][-dias * 288:]


# ── plano do dia (Claude, uma vez) ────────────────────────────────────────────
def _prompt_plano(c: dict, testes: list[dict], ontem: dict) -> str:
    return f"""# Plano do dia — day trade de cripto (SIMULADO) — {dados.agora():%d/%m/%Y}

Você é a mesa de análise. Quem opera é um robô com regras fixas em código; você define, para hoje,
quais estratégias ficam ligadas em cada par e os parâmetros, dentro dos limites. Só compra à vista,
sem alavancagem. Taxa 0,1% por lado. Sessão {c['inicio']}–{c['fim']}, zera tudo no fim.

Estratégias:
- rompimento: compra quando a vela de 5 min fecha acima da máxima das últimas `janela` velas, acima da
  média de 50 e com volume `volume`x a média. Stop = `k_atr` ATR abaixo; alvo = `rr` vezes o risco.
- vwap: em tendência de alta (média 20 > 50), compra quando o preço toca a VWAP da sessão
  (tolerância `toque`%) e vira para cima. Stop abaixo da mínima/VWAP (`k_atr` ATR); alvo `rr` x risco.
Limites: {json.dumps(LIMITES)}
Parâmetros atuais: {json.dumps(c['estrategias'])}

## Teste nas velas de 5 min dos últimos 7 dias (já com taxas; R = múltiplos do risco)
```json
{json.dumps(testes, ensure_ascii=False, indent=1)}
```

## Ontem
```json
{json.dumps(ontem, ensure_ascii=False, indent=1)}
```

Notícias: faça no máximo 4 buscas na web sobre o que move estas moedas HOJE (agenda do Fed/juros
dos EUA, ETFs de bitcoin, regulação, falhas de rede ou de corretoras). Se houver evento forte com hora
marcada, diga no texto o horário para evitar operar perto dele.

Regras para decidir: desligue a estratégia num par se o teste tiver R médio negativo com 8+ operações;
com poucas operações, não conclua nada (mantenha). Mude no máximo 2 parâmetros por estratégia e
explique. Desconfie de ajuste que só melhora o passado (sobreajuste): prefira mudanças pequenas.

Responda SÓ com este JSON:
```json
{{"por_par": {{"BTCBRL": {{"rompimento": {{"ligada": true, "janela": 12, "k_atr": 1.5, "rr": 2.0, "volume": 1.5}},
                          "vwap": {{"ligada": true, "toque": 0.15, "k_atr": 0.6, "rr": 1.8}}}}}},
  "evitar": [{{"inicio": "HH:MM", "fim": "HH:MM", "motivo": "evento"}}],
  "revisao": "markdown curto (até 12 linhas): o que aconteceu ontem, notícias, o que o teste mostra, o que muda hoje e por quê"}}
```
"""


def _limitar(por_par: dict, c: dict) -> dict:
    out = {}
    for par, ests in (por_par or {}).items():
        if par not in c["pares"] or not isinstance(ests, dict):
            continue
        out[par] = {}
        for nome, v in ests.items():
            if nome not in LIMITES or not isinstance(v, dict):
                continue
            p = {"ligada": bool(v.get("ligada", True))}
            for k, (a, b) in LIMITES[nome].items():
                try:
                    p[k] = max(a, min(b, float(v.get(k, c["estrategias"][nome][k]))))
                except (TypeError, ValueError):
                    p[k] = c["estrategias"][nome][k]
            out[par][nome] = p
    return out


def plano_do_dia(analistas=None, fonte_hist=None) -> dict:
    """Testa as estratégias nos últimos dias e pede aos analistas o plano de hoje (uma chamada)."""
    if ESTADO["planejando"]:
        raise RuntimeError("o plano do dia já está sendo feito")
    ESTADO["planejando"] = True
    try:
        c = config()
        testes = []
        for par in c["pares"]:
            try:
                vs = (fonte_hist or historico_5m)(par, 7)
            except dados.SemDados as e:
                testes.append({"par": par, "erro": str(e)[:120]})
                continue
            for nome in c["estrategias"]:
                testes.append(backtest(par, vs, c, nome))
        ontem_dia = (dados.agora().date() - dt.timedelta(days=1)).isoformat()
        ops = operacoes_do_dia(ontem_dia)
        ontem = {"operacoes": len(ops), "resultado": round(sum(o["resultado"] or 0 for o in ops), 2),
                 "por_estrategia": {n: [o["r"] for o in ops if o["estrategia"] == n] for n in c["estrategias"]},
                 "saidas": [o["motivo_saida"] for o in ops]}
        if analistas is None:
            from haizen import executor, uso
            modelo = uso.modelo("trade")
            args = ["-p", "Siga a entrada e responda só com o JSON pedido.", "--output-format", "json",
                    "--permission-mode", "dontAsk", "--strict-mcp-config", "--allowedTools", "WebSearch",
                    *(["--model", modelo] if modelo else [])]
            texto = executor._rodar_claude(args, _prompt_plano(c, testes, ontem), dados.pasta() / "mesa", 600,
                                           origem="trade", referencia="plano do day trade")
            from haizen.trade import _json_da_resposta
            resp = _json_da_resposta(texto)
        else:
            resp = analistas(_prompt_plano(c, testes, ontem))
        c = config()
        c["por_par"] = _limitar(resp.get("por_par"), c)
        c["plano_dia"] = _hoje()
        c["plano_texto"] = str(resp.get("revisao") or "")[:4000]
        c["evitar"] = [{"inicio": str(x.get("inicio", ""))[:5], "fim": str(x.get("fim", ""))[:5], "motivo": str(x.get("motivo", ""))[:120]}
                       for x in (resp.get("evitar") or []) if isinstance(x, dict)][:6]
        c["plano_testes"] = testes
        _gravar_config(c)
        with _con() as con:
            con.execute("INSERT OR IGNORE INTO dias (dia) VALUES (?)", (_hoje(),))
            con.execute("UPDATE dias SET revisao=? WHERE dia=?", (c["plano_texto"], _hoje()))
        _evento("Plano do dia pronto: " + ", ".join(
            f"{p}: " + "/".join(n for n, v in e.items() if v.get("ligada")) for p, e in c["por_par"].items()))
        return c
    finally:
        ESTADO["planejando"] = False


# ── laço ──────────────────────────────────────────────────────────────────────
_LACO = {"thread": None}


def iniciar() -> None:
    import os
    import sys
    if os.environ.get("HAIZEN_DAYTRADE", "1") == "0" or ("unittest" in sys.modules and os.environ.get("HAIZEN_DAYTRADE") != "1"):
        return
    if _LACO["thread"] and _LACO["thread"].is_alive():
        return

    def _laco():
        while True:
            try:
                c = config()
                ESTADO["rodando"] = bool(c["ativo"])
                if c["ativo"] or abertas():
                    passo()
                    _fechar_dia_se_preciso(c)
                if c["ativo"] and c["plano_ia"] and na_sessao(c) and c.get("plano_dia") != _hoje() and not ESTADO["planejando"]:
                    from haizen import executor
                    from haizen.trade import _limite_deixa
                    if executor.claude_disponivel() and _limite_deixa():
                        threading.Thread(target=_plano_seguro, daemon=True, name="daytrade-plano").start()
            except Exception as e:  # noqa: BLE001
                ESTADO["erro"] = str(e)[:300]
                print(f"[Day trade] {e}")
            time.sleep(INTERVALO)
    _LACO["thread"] = threading.Thread(target=_laco, daemon=True, name="daytrade")
    _LACO["thread"].start()


def _plano_seguro() -> None:
    try:
        plano_do_dia()
    except Exception as e:  # noqa: BLE001
        c = config()
        c["plano_dia"] = _hoje()            # não tenta de novo o dia todo; o robô segue com os parâmetros atuais
        _gravar_config(c)
        _evento(f"Plano do dia falhou ({str(e)[:160]}); seguindo com os parâmetros de ontem")


def _fechar_dia_se_preciso(c: dict) -> None:
    if na_sessao(c):
        return
    with _con() as con:
        d = con.execute("SELECT * FROM dias WHERE dia=?", (_hoje(),)).fetchone()
        if not d or d["fim"]:
            return
    e = estado()
    ops = operacoes_do_dia()
    with _con() as con:
        con.execute("UPDATE dias SET fim=?, resultado=?, operacoes=? WHERE dia=?",
                    (e["patrimonio"], round(sum(o["resultado"] or 0 for o in ops if o["status"] == "fechada"), 2), len(ops), _hoje()))


# ── para a tela ───────────────────────────────────────────────────────────────
def grafico(par: str) -> dict:
    c = config()
    vs = velas(par, "5m", 288)
    desde = inicio_sessao(c, dados.agora())
    desde_ts = _ts_br(desde)
    sessao = [v for v in vs if v["t"] >= desde_ts] or vs[-60:]
    vw, acum_pv, acum_v = [], 0.0, 0.0
    for v in sessao:
        acum_pv += (v["h"] + v["l"] + v["c"]) / 3 * v["v"]
        acum_v += v["v"]
        vw.append(round(acum_pv / acum_v, 6) if acum_v else None)
    ops = [o for o in operacoes_do_dia() if o["par"] == par]
    return {"par": par, "velas": [{k: v[k] for k in ("t", "o", "h", "l", "c")} for v in sessao], "vwap": vw,
            "operacoes": [{k: o[k] for k in ("entrada_em", "preco_entrada", "saida_em", "preco_saida", "resultado", "status", "stop", "alvo")} for o in ops]}


def curva() -> list[dict]:
    with _con() as con:
        return [dict(x) for x in con.execute("SELECT dia, inicio, fim, resultado, operacoes, travado FROM dias ORDER BY dia")]


def estatisticas() -> dict:
    with _con() as con:
        ops = [dict(x) for x in con.execute("SELECT * FROM operacoes WHERE status='fechada'")]
    rs = [o["r"] for o in ops if o["r"] is not None]
    ganhos = [o["resultado"] for o in ops if (o["resultado"] or 0) > 0]
    perdas = [o["resultado"] for o in ops if (o["resultado"] or 0) <= 0]
    return {"operacoes": len(ops), "acerto": round(len(ganhos) / len(ops) * 100, 1) if ops else None,
            "r_medio": round(sum(rs) / len(rs), 2) if rs else None,
            "fator_lucro": round(sum(ganhos) / abs(sum(perdas)), 2) if perdas and sum(perdas) else None,
            "taxas": round(sum(o["custos"] or 0 for o in ops), 2),
            "por_estrategia": {n: {"operacoes": len([o for o in ops if o["estrategia"] == n]),
                                   "resultado": round(sum(o["resultado"] or 0 for o in ops if o["estrategia"] == n), 2)}
                               for n in PADRAO["estrategias"]}}


def painel() -> dict:
    c = config()
    criar()
    with _con() as con:
        recentes = [dict(x) for x in con.execute("SELECT * FROM operacoes ORDER BY id DESC LIMIT 60")]
    return {"config": {k: v for k, v in c.items() if k != "plano_testes"}, "testes": c.get("plano_testes") or [],
            "estado": estado(), "na_sessao": na_sessao(c), "robo": {**{k: ESTADO[k] for k in ("rodando", "ultimo_passo", "erro", "planejando")},
                                                                  "eventos": ESTADO["eventos"][:30]},
            "precos": ESTADO["precos"], "operacoes": recentes, "boletas": boletas(limite=30),
            "pendentes": boletas(pendentes=True), "curva": curva(), "estatisticas": estatisticas(),
            "nomes": NOMES, "limites": LIMITES,
            "traders": {k: {**v, **humor(k, c)} for k, v in TRADERS.items()},
            "placar": _placar()}


def _placar() -> dict:
    ops = [o for o in operacoes_do_dia() if o["status"] == "fechada"]
    return {"vitorias": sum(1 for o in ops if (o["resultado"] or 0) > 0),
            "derrotas": sum(1 for o in ops if (o["resultado"] or 0) <= 0),
            "sequencia": ["v" if (o["resultado"] or 0) > 0 else "d" for o in reversed(ops)]}


def traders_predio() -> list[dict]:
    """Os traders na mesa de operações do prédio."""
    try:
        c = config()
        sessao = bool(c["ativo"]) and na_sessao(c)
        ab = abertas()
        pend = boletas(pendentes=True)
    except Exception:  # noqa: BLE001
        return []
    out = []
    for nome, t in TRADERS.items():
        h = humor(nome, c)
        minha = next((o for o in ab if o["estrategia"] == nome), None)
        bol = next((b for b in pend if b["estrategia"] == nome), None)
        if bol:
            estado_, ativ = "esperando_voce", f"boleta de {bol['par'][:-3]} esperando o seu SIM"
        elif minha:
            ult = ESTADO["precos"].get(minha["par"], minha["preco_entrada"])
            estado_, ativ = "trabalhando", f"comprado em {minha['par'][:-3]} ({(ult / minha['preco_entrada'] - 1) * 100:+.2f}%)"
        elif not sessao or not c["estrategias"][nome]["ligada"]:
            estado_, ativ = "livre", "fora do pregão" if not sessao else "estratégia desligada"
        elif h["humor"] == "perigo":
            estado_, ativ = "erro", h["motivo"]
        else:
            estado_, ativ = "na_fila", f"de olho no gráfico · {h['vitorias']}V {h['derrotas']}D · {h['humor']}"
        out.append({"nome": f"dt-{nome}", "titulo": f"{t['nome']} · {t['titulo']}", "cor": t["cor"], "estado": estado_,
                    "atividade": ativ, "humor": h["humor"], "rota": "daytrade"})
    return out


def para_o_predio() -> dict:
    c = config()
    try:
        e = estado()
    except Exception:  # noqa: BLE001
        return {"ativo": False}
    return {"ativo": bool(c["ativo"]) and na_sessao(c), "posicoes": len(e["posicoes"]), "dia_pct": e["dia_pct"],
            "boletas": len(boletas(pendentes=True)),
            "travado": e["travado"], "planejando": ESTADO["planejando"]}

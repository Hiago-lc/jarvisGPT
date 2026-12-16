"""Dados de mercado da sala de Trade.

- B3 (ações, FIIs, ETFs, BDRs): brapi.dev, plano gratuito — 1 ticker por chamada, histórico de até
  3 meses, cotação com ~30 min de atraso, 15.000 chamadas/mês. Só serve para swing trade.
- Cripto: API pública da Binance (pares em BRL; o plano gratuito da brapi não tem cripto).
- CDI e Selic: API pública do Banco Central (SGS).

Tudo passa por um cache em disco e por um contador mensal de chamadas à brapi, com teto abaixo do
limite do plano: se o teto chegar, as análises usam o último dado guardado em vez de estourar.
O token da brapi fica criptografado (haizen.segredo), nunca em texto puro nem no repositório.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BRAPI = "https://brapi.dev/api"
# Só dados públicos de mercado: o endereço "market data only" da Binance não bloqueia por país (o
# api.binance.com responde 451 para servidores em lugares restritos, como os EUA). O outro fica de reserva.
BINANCE_HOSTS = ["https://data-api.binance.vision/api/v3", "https://api.binance.com/api/v3"]
BINANCE = BINANCE_HOSTS[0]
BCB = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{serie}/dados/ultimos/{n}?formato=json"
TETO_MENSAL = int(os.environ.get("HAIZEN_BRAPI_TETO", "14000"))     # o gratuito dá 15.000
SEM_TOKEN = {"PETR4", "VALE3", "ITUB4", "MGLU3"}                       # a brapi libera estes sem chave
_TRAVA = threading.Lock()


class SemDados(RuntimeError):
    pass


def agora() -> dt.datetime:
    """Hora de Brasília (o servidor pode estar em UTC), sem fuso, para comparar com horários do config."""
    from zoneinfo import ZoneInfo
    return dt.datetime.now(ZoneInfo("America/Sao_Paulo")).replace(tzinfo=None)


# ── onde guardar ──────────────────────────────────────────────────────────────
def pasta() -> Path:
    from core.data_paths import data_dir
    p = Path(data_dir()) / "trade"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _ler(nome: str, padrao):
    try:
        return json.loads((pasta() / nome).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return padrao


def _gravar(nome: str, dados) -> None:
    arq = pasta() / nome
    tmp = arq.with_suffix(".tmp")
    tmp.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
    tmp.replace(arq)


# ── token da brapi (criptografado) ────────────────────────────────────────────
def salvar_token(token: str) -> None:
    from haizen import segredo
    token = (token or "").strip()
    _gravar("brapi.json", {"token": segredo.fechar(token) if token else ""})


def _token() -> str:
    env = os.environ.get("BRAPI_TOKEN", "").strip()
    if env:
        return env
    from haizen import segredo
    guardado = _ler("brapi.json", {}).get("token", "")
    try:
        return segredo.abrir(guardado) if guardado else ""
    except Exception:  # noqa: BLE001
        return ""


def tem_token() -> bool:
    return bool(_token())


# ── contador mensal ───────────────────────────────────────────────────────────
def _mes() -> str:
    return dt.date.today().strftime("%Y-%m")


def uso_brapi() -> dict:
    c = _ler("contador.json", {})
    usadas = c.get("usadas", 0) if c.get("mes") == _mes() else 0
    return {"mes": _mes(), "usadas": usadas, "teto": TETO_MENSAL, "restam": max(0, TETO_MENSAL - usadas)}


def _contar() -> None:
    with _TRAVA:
        c = uso_brapi()
        _gravar("contador.json", {"mes": c["mes"], "usadas": c["usadas"] + 1})


# ── HTTP ──────────────────────────────────────────────────────────────────────
def _get(url: str, headers: dict | None = None, timeout: int = 20):
    req = urllib.request.Request(url, headers={"User-Agent": "Atlas-HAIZEN/1.0", "Accept": "application/json",
                                               **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:      # noqa: S310 (URLs fixas acima)
        return json.loads(r.read().decode("utf-8"))


_BINANCE_OK = {"host": BINANCE_HOSTS[0]}


def binance(caminho: str, params: dict, timeout: int = 15):
    """GET num endpoint público da Binance, tentando os endereços em ordem (lembra o que funcionou)."""
    ordem = [_BINANCE_OK["host"]] + [h for h in BINANCE_HOSTS if h != _BINANCE_OK["host"]]
    ultimo = ""
    for host in ordem:
        try:
            r = _get(f"{host}{caminho}?{urllib.parse.urlencode(params)}", timeout=timeout)
            _BINANCE_OK["host"] = host
            return r
        except urllib.error.HTTPError as e:
            ultimo = "a Binance bloqueia o país deste servidor (451)" if e.code == 451 else f"HTTP {e.code}"
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            ultimo = str(e)[:160]
    raise SemDados(f"Binance indisponível: {ultimo}")


def _brapi(caminho: str, params: dict) -> dict:
    if uso_brapi()["restam"] <= 0:
        raise SemDados("o limite mensal de consultas da brapi chegou ao teto; usando os dados guardados")
    tk = _token()
    simbolo = (params.get("symbols") or "").upper()
    if not tk and simbolo not in SEM_TOKEN:
        raise SemDados("falta a chave gratuita da brapi (Trade → Configurar)")
    url = f"{BRAPI}{caminho}?{urllib.parse.urlencode(params)}"
    _contar()
    try:
        return _get(url, {"Authorization": f"Bearer {tk}"} if tk else None)
    except urllib.error.HTTPError as e:
        corpo = ""
        try:
            corpo = e.read().decode("utf-8", "replace")[:200]
        except Exception:  # noqa: BLE001
            pass
        raise SemDados(f"brapi respondeu {e.code} para {simbolo}: {corpo}") from None
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        raise SemDados(f"brapi fora do ar ({e})") from None


# ── ativos ────────────────────────────────────────────────────────────────────
def classe(ticker: str) -> str:
    t = ticker.upper()
    if t.endswith("BRL") and len(t) <= 8 and not t[-4].isdigit():
        return "cripto"
    if t.endswith("34") or t.endswith("35") or t.endswith("39") or t.endswith("32") or t.endswith("33"):
        return "bdr"
    if t.endswith("11"):
        return "etf" if t in ETFS else "fii" if t in FIIS or not t.startswith(tuple(UNITS)) else "acao"
    return "acao"


ETFS = {"BOVA11", "IVVB11", "SMAL11", "HASH11", "QBTC11", "DIVO11", "BOVV11", "NASD11", "XINA11", "GOLD11", "ETHE11"}
FIIS = {"HGLG11", "KNRI11", "XPML11", "MXRF11", "VISC11", "KNCR11", "HGRU11", "BTLG11", "XPLG11", "KNIP11", "CPTS11"}
UNITS = ("TAEE", "SANB", "KLBN", "ENGI", "ALUP", "BPAC", "SAPR", "TIET", "IGTI")

LISTA_PADRAO = [
    # ações líquidas
    "PETR4", "VALE3", "ITUB4", "BBDC4", "BBAS3", "B3SA3", "WEGE3", "ABEV3", "RENT3", "SUZB3",
    "PRIO3", "RADL3", "EQTL3", "LREN3", "GGBR4", "VIVT3", "TOTS3", "EMBR3", "SBSP3", "BPAC11",
    # FIIs
    "HGLG11", "KNRI11", "XPML11", "MXRF11", "VISC11", "KNCR11",
    # ETFs
    "BOVA11", "IVVB11", "SMAL11", "HASH11",
    # BDRs
    "AAPL34", "MSFT34", "NVDC34", "AMZO34", "GOGL34",
    # cripto (Binance, em reais)
    "BTCBRL", "ETHBRL", "SOLBRL",
]


# ── histórico e cotação ───────────────────────────────────────────────────────
def _cache_hist() -> dict:
    return _ler("historico.json", {})


def historico(ticker: str, forcar: bool = False) -> list[dict]:
    """Barras diárias (até 3 meses), da mais antiga para a mais nova:
    [{"t": unix, "o","h","l","c","v"}]. Uma consulta por ativo por dia; depois vem do cache."""
    ticker = ticker.upper().strip()
    cache = _cache_hist()
    item = cache.get(ticker) or {}
    hoje = dt.date.today().isoformat()
    if item.get("dia") == hoje and item.get("barras") and not forcar:
        return item["barras"]
    try:
        barras = _hist_binance(ticker) if classe(ticker) == "cripto" else _hist_brapi(ticker)
    except SemDados:
        if item.get("barras"):
            return item["barras"]                # sem rede ou sem cota: o último que temos
        raise
    if barras:
        with _TRAVA:
            cache = _cache_hist()
            cache[ticker] = {"dia": hoje, "barras": barras}
            _gravar("historico.json", cache)
    return barras


def _hist_brapi(ticker: str) -> list[dict]:
    d = _brapi("/v2/stocks/historical", {"symbols": ticker, "range": "3mo", "interval": "1d", "sortOrder": "asc"})
    res = (d.get("results") or [{}])[0]
    pontos = ((res.get("data") or {}).get("historicalDataPrice")) or []
    barras = []
    for p in pontos:
        c = p.get("adjustedClose") or p.get("close")
        if c is None or p.get("date") is None:
            continue
        fator = (c / p["close"]) if p.get("close") else 1.0     # ajusta o-h-l pela mesma proporção
        barras.append({"t": int(p["date"]), "o": (p.get("open") or c) * fator, "h": (p.get("high") or c) * fator,
                       "l": (p.get("low") or c) * fator, "c": c, "v": p.get("volume") or 0})
    barras.sort(key=lambda b: b["t"])
    if not barras:
        raise SemDados(f"a brapi não trouxe histórico de {ticker}")
    return barras


def _hist_binance(par: str) -> list[dict]:
    linhas = binance("/klines", {"symbol": par, "interval": "1d", "limit": 100})
    barras = [{"t": int(l[0]) // 1000, "o": float(l[1]), "h": float(l[2]), "l": float(l[3]), "c": float(l[4]),
               "v": float(l[7])} for l in linhas]       # l[7] = volume em reais (quote asset)
    if not barras:
        raise SemDados(f"a Binance não trouxe histórico de {par}")
    return barras


def cotacao(ticker: str) -> dict:
    """Preço agora (com o atraso do plano): {"preco","variacao","quando"}. Cache de 10 min."""
    ticker = ticker.upper().strip()
    cache = _ler("cotacoes.json", {})
    c = cache.get(ticker)
    if c and time.time() - c.get("lido", 0) < 600:
        return c
    try:
        if classe(ticker) == "cripto":
            d = binance("/ticker/24hr", {"symbol": ticker})
            c = {"preco": float(d["lastPrice"]), "variacao": float(d["priceChangePercent"]),
                 "maxima": float(d["highPrice"]), "minima": float(d["lowPrice"]), "quando": int(time.time())}
        else:
            d = _brapi("/v2/stocks/quote", {"symbols": ticker})
            dado = ((d.get("results") or [{}])[0]).get("data") or {}
            if dado.get("regularMarketPrice") is None:
                raise SemDados(f"sem cotação de {ticker}")
            quando = dado.get("regularMarketTime")
            if isinstance(quando, str):
                try:
                    quando = int(dt.datetime.fromisoformat(quando.replace("Z", "+00:00")).timestamp())
                except ValueError:
                    quando = int(time.time())
            c = {"preco": float(dado["regularMarketPrice"]), "variacao": float(dado.get("regularMarketChangePercent") or 0),
                 "maxima": float(dado.get("regularMarketDayHigh") or dado["regularMarketPrice"]),
                 "minima": float(dado.get("regularMarketDayLow") or dado["regularMarketPrice"]),
                 "quando": int(quando or time.time())}
    except (SemDados, urllib.error.URLError, TimeoutError, KeyError, ValueError) as e:
        if c:
            return {**c, "velho": True}
        raise SemDados(str(e)) from None
    c["lido"] = time.time()
    with _TRAVA:
        cache = _ler("cotacoes.json", {})
        cache[ticker] = c
        _gravar("cotacoes.json", cache)
    return c


# ── juros (Banco Central) ─────────────────────────────────────────────────────
def juros() -> dict:
    """{"cdi_dia": % ao dia, "cdi_ano": % ao ano, "selic": meta % ao ano}. Cache de 12 h."""
    c = _ler("juros.json", {})
    if c and time.time() - c.get("lido", 0) < 43200:
        return c
    try:
        cdi = _get(BCB.format(serie=12, n=1))[0]            # CDI diário (% ao dia)
        selic = _get(BCB.format(serie=432, n=1))[0]         # meta Selic (% ao ano)
        dia = float(str(cdi["valor"]).replace(",", "."))
        c = {"cdi_dia": dia, "cdi_ano": round(((1 + dia / 100) ** 252 - 1) * 100, 2),
             "selic": float(str(selic["valor"]).replace(",", ".")), "lido": time.time()}
        _gravar("juros.json", c)
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, IndexError):
        if not c:
            c = {"cdi_dia": 0.0, "cdi_ano": 0.0, "selic": 0.0, "lido": 0, "erro": "Banco Central fora do ar"}
    return c


def cdi_acumulado(desde: dt.date) -> float | None:
    """CDI acumulado (%) desde uma data, pela série diária do Banco Central (cache diário)."""
    hoje = dt.date.today()
    if desde >= hoje:
        return 0.0
    c = _ler("cdi_serie.json", {})
    if c.get("dia") != hoje.isoformat():
        try:
            dias = min(1500, max(5, (hoje - desde).days))
            serie = _get(BCB.format(serie=12, n=dias))
            c = {"dia": hoje.isoformat(), "serie": [[s["data"], float(str(s["valor"]).replace(",", "."))] for s in serie]}
            _gravar("cdi_serie.json", c)
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError):
            pass
    if not c.get("serie"):
        return None                              # sem a série do Banco Central: não inventa 0%
    fator = 1.0
    for data, valor in c.get("serie", []):
        d = dt.datetime.strptime(data, "%d/%m/%Y").date()
        if d > desde:
            fator *= 1 + valor / 100
    return round((fator - 1) * 100, 2)

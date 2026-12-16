"""Sala de Trade do Atlas: swing trade com carteira SIMULADA.

Equipe (o que cada um faz, e quem faz de verdade):
- Operador (código): baixa cotações, calcula indicadores, executa ordens simuladas, confere stop/alvo.
- Analista técnico, de fundamentos e de macro/notícias (Claude): leem a triagem e, num debate de
  compra contra venda, propõem no máximo poucas operações com entrada, stop, alvo e tese.
- Gestor de risco (código): aplica regras fixas, veta o que não passa e decide o tamanho.

Nada sai para corretora: fase 1 e 2 são simulação. O modo real assistido (boleta para você executar)
só depois de meses de simulação, e nunca com ordem automática sem o seu OK.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import threading
import time
from pathlib import Path

from haizen.trade import carteira, dados, indicadores, risco

EQUIPE = [
    {"nome": "tecnico", "titulo": "Analista técnico", "cor": "#2F7F94"},
    {"nome": "fundamentos", "titulo": "Analista de fundamentos", "cor": "#7A4FA3"},
    {"nome": "macro", "titulo": "Macro e notícias", "cor": "#E8B23A"},
    {"nome": "risco", "titulo": "Gestor de risco", "cor": "#C2483B"},
    {"nome": "operador", "titulo": "Operador", "cor": "#9BC53D"},
]
MAX_CANDIDATOS = 8
TIMEOUT = int(os.environ.get("HAIZEN_TRADE_TIMEOUT", "900"))
ESTADO = {"fase": "", "desde": 0.0, "progresso": "", "erro": "", "ultima": "", "eventos": []}
_TRAVA = threading.Lock()


# ── configuração ──────────────────────────────────────────────────────────────
def _arq_config() -> Path:
    return dados.pasta() / "config.json"


PADRAO = {"ativa": True, "horario": "18:40", "lista": list(dados.LISTA_PADRAO), "capital_inicial": 100_000.0,
          "regras": {}, "whatsapp": False, "ultima_rodada": "", "modo": "simulado", "classes_extra": {}}


def config() -> dict:
    try:
        salvo = json.loads(_arq_config().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        salvo = {}
    c = {**PADRAO, **salvo}
    if "ativa" not in salvo:
        # rodada automática só depois que a sala foi configurada (chave da brapi salva):
        # um Atlas recém-instalado não gasta a assinatura com uma sala que ninguém abriu
        c["ativa"] = dados.tem_token()
    c["modo"] = "simulado"             # o único que existe por enquanto
    return c


def salvar_config(novo: dict) -> dict:
    c = config()
    if "lista" in novo:
        vistos, lista = set(), []
        for t in novo["lista"] if isinstance(novo["lista"], list) else re.split(r"[\s,;]+", str(novo["lista"])):
            t = re.sub(r"[^A-Z0-9]", "", str(t).upper())
            if 4 <= len(t) <= 10 and t not in vistos:
                vistos.add(t)
                lista.append(t)
        c["lista"] = lista[:60]
    if "horario" in novo and re.fullmatch(r"\d{2}:\d{2}", str(novo["horario"])):
        c["horario"] = novo["horario"]
    for k in ("ativa", "whatsapp"):
        if k in novo:
            c[k] = bool(novo[k])
    if "regras" in novo and isinstance(novo["regras"], dict):
        r = {}
        for k, v in novo["regras"].items():
            if k == "max_por_classe" and isinstance(v, dict):
                r[k] = {kk: float(vv) for kk, vv in v.items() if kk in risco.PADRAO["max_por_classe"]}
            elif k in risco.PADRAO:
                r[k] = float(v)
        c["regras"] = {**c.get("regras", {}), **r}
    _arq_config().write_text(json.dumps(c, ensure_ascii=False, indent=1), encoding="utf-8")
    return c


# ── triagem (código) ──────────────────────────────────────────────────────────
def triagem(lista: list[str], posicoes_abertas: list[dict], aviso=None) -> dict:
    """Indicadores de todos os ativos da lista e das posições; devolve os candidatos ordenados."""
    resumos, falhas = {}, {}
    todos = list(dict.fromkeys([*lista, *[p["ticker"] for p in posicoes_abertas]]))
    for i, t in enumerate(todos, 1):
        if aviso:
            aviso(f"baixando cotações ({i}/{len(todos)})")
        try:
            r = indicadores.resumo(dados.historico(t))
        except dados.SemDados as e:
            falhas[t] = str(e)[:160]
            continue
        r["classe"] = dados.classe(t)
        r["sinais"] = indicadores.sinais(r)
        r["placar"] = indicadores.placar(r)
        resumos[t] = r
    abertos = {p["ticker"] for p in posicoes_abertas}
    candidatos = sorted((t for t, r in resumos.items() if r.get("sinais") and t not in abertos),
                        key=lambda t: -resumos[t]["placar"])[:MAX_CANDIDATOS]
    return {"resumos": resumos, "candidatos": candidatos, "falhas": falhas}


# ── os analistas (Claude) ─────────────────────────────────────────────────────
INSTRUCAO = ("Você é a mesa de análise da sala de Trade do Atlas. Siga o roteiro da entrada e responda "
             "SÓ com o bloco ```json pedido no fim.")


def montar_prompt(tri: dict, est: dict, juros: dict, regras: dict) -> str:
    cand = {t: tri["resumos"][t] for t in tri["candidatos"]}
    pos = [{"posicao_id": p["id"], "ticker": p["ticker"], "classe": p["classe"], "qtd": p["qtd"], "preco_medio": p["preco"],
            "stop": p["stop"], "alvo": p["alvo"], "ultimo": p["ultimo"], "resultado_pct": p["resultado_pct"],
            "dias": round((time.time() - p["aberta_em"]) / 86400), "tese": (p.get("tese") or "")[:300],
            "indicadores": tri["resumos"].get(p["ticker"])} for p in est["posicoes"]]
    return _prompt(cand, pos, est, juros, regras)


def _prompt(cand, pos, est, juros, regras) -> str:          # (montar_prompt chama este; separado para os testes)
    return f"""# Rodada da sala de Trade — {dt.date.today():%d/%m/%Y}

Carteira SIMULADA (dinheiro fictício) de swing trade: operações de dias a poucas semanas, só COMPRADAS
(sem vender a descoberto), em ações, FIIs, ETFs e BDRs da B3 e cripto em reais. As cotações da B3 têm
~30 min de atraso e o histórico é de ~3 meses. Os indicadores abaixo já foram calculados em código:
use-os, não refaça contas.

## Quem fala, nesta ordem
1. **Analista técnico** — para cada candidato: tendência, ponto de entrada, onde a tese fica errada
   (stop técnico, abaixo de suporte e a pelo menos {regras['stop_min_atr']} ATR), alvo realista (resistência, 2–3 ATR).
2. **Analista de fundamentos** — para ações/FIIs/BDRs, o que importa para as próximas semanas
   (resultado trimestral, dividendos/rendimentos, endividamento, vacância no FII). Pode usar a busca na
   web (no máximo 6 buscas na rodada toda, em fontes confiáveis: RI da empresa, CVM, B3, imprensa
   econômica). Para cripto e ETF, diga o que move o ativo.
3. **Macro e notícias** — Selic {juros.get('selic')}% a.a., CDI {juros.get('cdi_ano')}% a.a. O que no cenário
   (juros, dólar, commodities, fluxo, eventos da semana) ajuda ou atrapalha cada candidato.
4. **Debate** — para cada candidato, o melhor argumento CONTRA a compra. Só siga com a ideia se ela
   sobreviver ao argumento contrário. Ficar de fora é uma decisão válida e frequente.
5. **Carteira** — para cada posição aberta: manter, vender (tese quebrou, ficou parada tempo demais) ou
   ajustar (subir o stop para proteger ganho; o stop nunca desce).

Regras do gestor de risco (ele confere depois, em código, e veta o que não passar): stop a no máximo
{regras['stop_max']}% e no mínimo {regras['stop_min_atr']} ATR da entrada; retorno/risco ≥ {regras['rr_minimo']};
entrada a no máximo 5% do preço atual; até {int(regras['max_posicoes'])} posições. O TAMANHO não é com você.

## Dados
Patrimônio simulado: R$ {est['patrimonio']:.2f} · caixa R$ {est['caixa']:.2f} · resultado no mês {est['resultado_mes_pct']}%

### Candidatos da triagem (sinais técnicos de hoje)
```json
{json.dumps(cand, ensure_ascii=False, indent=1)}
```

### Posições abertas
```json
{json.dumps(pos, ensure_ascii=False, indent=1)}
```

## Resposta
Só este bloco (sem texto fora dele). No máximo 3 ideias novas — as melhores, não todas; nenhuma é aceitável.
```json
{{"mercado": "2-3 frases sobre o cenário de hoje",
  "ideias": [{{"ticker": "XXXX4", "entrada": 0.0, "stop": 0.0, "alvo": 0.0, "confianca": "alta|media|baixa",
              "tese": "por que comprar, em 2-3 frases", "contra": "o melhor argumento contra e por que não derruba",
              "analistas": {{"tecnico": "1 frase", "fundamentos": "1 frase", "macro": "1 frase"}}}}],
  "descartados": [{{"ticker": "YYYY3", "motivo": "1 frase"}}],
  "carteira": [{{"posicao_id": 0, "acao": "manter|vender|ajustar", "stop": null, "alvo": null, "motivo": "1 frase"}}],
  "relatorio": "markdown curto (até 15 linhas) com o resumo da rodada para o dono da carteira"}}
```
"""


def _json_da_resposta(texto: str) -> dict:
    blocos = re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", texto or "", re.S)
    for b in reversed(blocos or []):
        try:
            return json.loads(b)
        except ValueError:
            continue
    i, f = (texto or "").find("{"), (texto or "").rfind("}")
    if i >= 0 and f > i:
        try:
            return json.loads(texto[i:f + 1])
        except ValueError:
            pass
    raise ValueError("os analistas não devolveram o JSON da rodada")


def _analistas(prompt: str) -> dict:
    from haizen import executor, uso
    modelo = uso.modelo("trade")
    pasta = dados.pasta() / "mesa"
    args = ["-p", INSTRUCAO, "--output-format", "json", "--permission-mode", "dontAsk", "--strict-mcp-config",
            "--allowedTools", "WebSearch", *(["--model", modelo] if modelo else [])]
    texto = executor._rodar_claude(args, prompt, pasta, TIMEOUT, origem="trade", referencia="rodada de trade")
    return _json_da_resposta(texto)


# ── a rodada ──────────────────────────────────────────────────────────────────
def _fase(fase: str, progresso: str = "") -> None:
    ESTADO.update(fase=fase, progresso=progresso, desde=ESTADO["desde"] if ESTADO["fase"] == fase else time.time())


def _evento(texto: str) -> None:
    ESTADO["eventos"] = [{"quando": time.time(), "texto": texto}, *ESTADO["eventos"]][:40]


def _num(x) -> float | None:
    try:
        return float(x) if x is not None and str(x).strip() != "" else None
    except (TypeError, ValueError):
        return None


def rodada(analistas=None) -> dict:
    """Uma rodada completa. `analistas` troca a chamada do Claude (testes)."""
    if not _TRAVA.acquire(blocking=False):
        raise RuntimeError("já tem uma rodada em andamento")
    try:
        ESTADO["erro"] = ""
        cfg = config()
        carteira.criar(cfg["capital_inicial"])
        regras = risco.regras(cfg.get("regras"))
        rodada_id = dados.agora().strftime("%Y-%m-%d %H:%M")

        _fase("dados", "conferindo ordens e stops")
        for e in carteira.conferir(barras_do_dia=True):
            _evento(e)
        est = carteira.estado(marcar=True)
        tri = triagem(cfg["lista"], est["posicoes"], aviso=lambda s: _fase("dados", s))
        juros = dados.juros()
        if not tri["candidatos"] and not est["posicoes"]:
            resposta = {"mercado": "", "ideias": [], "carteira": [], "descartados": [],
                        "relatorio": "Nenhum ativo da lista deu sinal de entrada hoje e não há posições abertas. "
                                     "Ficar de fora também é posição."}
        else:
            _fase("analise", f"{len(tri['candidatos'])} candidatos, {len(est['posicoes'])} posições")
            resposta = (analistas or _analistas)(montar_prompt(tri, est, juros, regras))

        _fase("risco", f"conferindo {len(resposta.get('ideias') or [])} propostas")
        aprovadas, vetadas = [], []
        est = carteira.estado()
        for p in (resposta.get("ideias") or [])[:3]:
            t = re.sub(r"[^A-Z0-9]", "", str(p.get("ticker", "")).upper())
            if not t:
                continue
            ind = tri["resumos"].get(t)
            if not ind:
                try:
                    ind = indicadores.resumo(dados.historico(t))
                except dados.SemDados:
                    ind = {"ok": False}
            prop = {"ticker": t, "classe": dados.classe(t), "entrada": _num(p.get("entrada")), "stop": _num(p.get("stop")),
                    "alvo": _num(p.get("alvo")), "tese": str(p.get("tese", "")), "contra": str(p.get("contra", "")),
                    "confianca": str(p.get("confianca", "")), "analistas": p.get("analistas") or {}}
            v = risco.avaliar(prop, est, ind, regras) if ind.get("ok") else \
                {"ok": False, "motivos": ["sem dados do ativo"], "qtd": 0}
            iid = carteira.registrar_ideia(rodada_id, prop, v)
            if v["ok"]:
                _fase("ordens", f"registrando {t}")
                carteira.enviar_compra(iid, prop, v["qtd"])
                est = carteira.estado()           # o caixa reservado entra na conta da próxima
                aprovadas.append(f"{t}: compra de {v['qtd']:g} a até {prop['entrada']:.2f} (stop {prop['stop']:.2f}, alvo {prop['alvo']:.2f})")
            else:
                vetadas.append(f"{t}: {'; '.join(v['motivos'])}")

        _fase("ordens", "ajustando a carteira")
        for a in resposta.get("carteira") or []:
            pid, acao = a.get("posicao_id"), str(a.get("acao", "")).lower()
            pos = next((x for x in est["posicoes"] if x["id"] == pid), None)
            if not pos or acao == "manter":
                continue
            if acao == "vender":
                r = carteira.fechar(pid, carteira.preco_atual(pos["ticker"], pos), f"analistas: {a.get('motivo', '')}"[:200])
                if r:
                    _evento(f"Vendeu {pos['ticker']} ({a.get('motivo', '')}) · R$ {r['resultado']:+,.2f}")
            elif acao == "ajustar":
                _evento(f"{pos['ticker']}: {carteira.ajustar(pid, _num(a.get('stop')), _num(a.get('alvo')))}")

        e = carteira.fotografar()
        rel = _relatorio(rodada_id, resposta, aprovadas, vetadas, e, tri)
        cfg = config()
        cfg["ultima_rodada"] = dt.date.today().isoformat()
        _arq_config().write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8")
        ESTADO["ultima"] = rodada_id
        _evento(f"Rodada concluída: {len(aprovadas)} aprovada(s), {len(vetadas)} vetada(s)")
        if cfg.get("whatsapp"):
            _avisar_whatsapp(aprovadas, vetadas, e)
        return {"aprovadas": aprovadas, "vetadas": vetadas, "relatorio": rel}
    except Exception as ex:  # noqa: BLE001
        ESTADO["erro"] = str(ex)[:600]
        raise
    finally:
        _fase("")
        _TRAVA.release()


def _relatorio(rodada_id, resposta, aprovadas, vetadas, e, tri) -> str:
    linhas = [f"# Rodada {rodada_id}", "", f"**Patrimônio simulado:** R$ {e['patrimonio']:,.2f} "
              f"({e['resultado_pct']:+.2f}% desde o início · {e['resultado_mes_pct']:+.2f}% no mês)", ""]
    if resposta.get("mercado"):
        linhas += ["## Cenário", resposta["mercado"], ""]
    linhas += ["## Aprovadas pelo gestor de risco"] + ([f"- {x}" for x in aprovadas] or ["- nenhuma"]) + [""]
    if vetadas:
        linhas += ["## Vetadas"] + [f"- {x}" for x in vetadas] + [""]
    if resposta.get("descartados"):
        linhas += ["## Descartadas no debate"] + [f"- {d.get('ticker')}: {d.get('motivo')}" for d in resposta["descartados"]] + [""]
    if resposta.get("relatorio"):
        linhas += ["## Resumo da mesa", resposta["relatorio"], ""]
    if tri.get("falhas"):
        linhas += ["## Sem dados hoje", ", ".join(sorted(tri["falhas"])), ""]
    linhas += ["_Carteira simulada: nenhuma ordem foi enviada a corretora. Não é recomendação de investimento._"]
    texto = "\n".join(linhas)
    pasta = dados.pasta() / "relatorios"
    pasta.mkdir(exist_ok=True)
    (pasta / f"{rodada_id[:10]}.md").write_text(texto, encoding="utf-8")
    return texto


def relatorio(dia: str = "") -> str:
    pasta = dados.pasta() / "relatorios"
    if dia:
        arq = pasta / f"{re.sub(r'[^0-9-]', '', dia)}.md"
    else:
        arqs = sorted(pasta.glob("*.md")) if pasta.is_dir() else []
        arq = arqs[-1] if arqs else None
    return arq.read_text(encoding="utf-8") if arq and arq.is_file() else ""


def _avisar_whatsapp(aprovadas, vetadas, e) -> None:
    try:
        from haizen import vigia
        texto = (f"Patrimônio simulado R$ {e['patrimonio']:,.2f} ({e['resultado_pct']:+.2f}%).\n"
                 + ("Ideias aprovadas:\n" + "\n".join(f"• {a}" for a in aprovadas) if aprovadas else "Nenhuma ideia nova hoje.")
                 + (f"\n{len(vetadas)} vetada(s) pelo gestor de risco." if vetadas else ""))
        vigia._whatsapp(f"📈 Atlas · Trade (simulado)\n{texto}")
    except Exception as ex:  # noqa: BLE001
        print(f"[Trade] WhatsApp: {ex}")


# ── agenda ────────────────────────────────────────────────────────────────────
def hora_de_rodar(agora: dt.datetime | None = None) -> bool:
    agora = agora or dados.agora()
    c = config()
    if not c["ativa"] or agora.weekday() >= 5 or c["ultima_rodada"] == agora.date().isoformat():
        return False
    h, m = map(int, c["horario"].split(":"))
    return (h, m) <= (agora.hour, agora.minute) and agora.hour < 23


def _limite_deixa() -> bool:
    try:
        from haizen import economia
        return not economia.decisao().get("so_urgentes")
    except Exception:  # noqa: BLE001
        return True


_AGENDA = {"thread": None, "ultima_conferida": 0.0}
INTERVALO_CONFERIR = 20 * 60


def iniciar_agenda() -> None:
    """Rodada diária depois do fechamento e conferência de ordens/stops a cada 20 min."""
    if os.environ.get("HAIZEN_TRADE_AGENDA", "1") == "0" or "unittest" in __import__("sys").modules and \
            os.environ.get("HAIZEN_TRADE_AGENDA") != "1":
        return
    if _AGENDA["thread"] and _AGENDA["thread"].is_alive():
        return

    def _laco():
        while True:
            try:
                if time.time() - _AGENDA["ultima_conferida"] >= INTERVALO_CONFERIR and config()["ativa"]:
                    _AGENDA["ultima_conferida"] = time.time()
                    if carteira.posicoes() or carteira.pendentes():
                        for e in carteira.conferir():
                            _evento(e)
                from haizen import executor
                if hora_de_rodar() and executor.claude_disponivel() and _limite_deixa() and not ESTADO["fase"]:
                    rodada()
            except Exception as e:  # noqa: BLE001
                print(f"[Trade] {e}")
            time.sleep(60)
    _AGENDA["thread"] = threading.Thread(target=_laco, daemon=True, name="trade-agenda")
    _AGENDA["thread"].start()


def em_segundo_plano() -> None:
    if ESTADO["fase"]:
        raise RuntimeError("já tem uma rodada em andamento")

    def _rodar():
        try:
            rodada()
        except Exception as e:  # noqa: BLE001
            print(f"[Trade] rodada: {e}")
    threading.Thread(target=_rodar, daemon=True, name="trade-rodada").start()


# ── para o prédio e para a tela ───────────────────────────────────────────────
def _mercado_b3_aberto(agora: dt.datetime | None = None) -> bool:
    agora = agora or dados.agora()
    return agora.weekday() < 5 and dt.time(10, 0) <= agora.time() <= dt.time(18, 0)


def equipe() -> list[dict]:
    fase, prog = ESTADO["fase"], ESTADO["progresso"]
    try:
        n_pos, n_pend = len(carteira.posicoes()), len(carteira.pendentes())
    except Exception:  # noqa: BLE001
        n_pos = n_pend = 0
    vigiando = (n_pos or n_pend) and _mercado_b3_aberto()
    atividades = {
        "dados": {"operador": prog or "baixando cotações"},
        "analise": {"tecnico": "lendo os gráficos dos candidatos", "fundamentos": "conferindo resultados e notícias",
                    "macro": "olhando juros, dólar e o noticiário", "risco": "esperando as propostas"},
        "risco": {"risco": prog or "conferindo as propostas"},
        "ordens": {"operador": prog or "registrando as ordens", "risco": "conferindo o tamanho"},
    }.get(fase, {})
    out = []
    for m in EQUIPE:
        ativ = atividades.get(m["nome"], "")
        estado = "trabalhando" if ativ and not ativ.startswith("esperando") else ("na_fila" if ativ else "livre")
        if not fase and m["nome"] == "operador" and vigiando:
            estado, ativ = "na_fila", f"acompanhando {n_pos} posição(ões)" + (f" e {n_pend} ordem(ns)" if n_pend else "")
        if not fase and ESTADO["erro"] and m["nome"] == "operador":
            estado, ativ = "erro", "a última rodada falhou"
        out.append({**m, "estado": estado, "atividade": ativ})
    return out


def para_o_predio() -> dict:
    try:
        e = carteira.estado()
        resumo = f"Carteira simulada {e['resultado_pct']:+.2f}% · {len(e['posicoes'])} posição(ões)"
    except Exception:  # noqa: BLE001
        resumo = "Carteira simulada"
    try:
        from haizen.trade import daytrade
        traders = daytrade.traders_predio()
    except Exception:  # noqa: BLE001
        traders = []
    return {"equipe": equipe() + traders, "resumo": resumo, "fase": ESTADO["fase"]}


def painel() -> dict:
    cfg = config()
    carteira.criar(cfg["capital_inicial"])
    e = carteira.estado()
    try:
        bova = dados.historico("BOVA11")
        desde = dt.datetime.fromtimestamp(e["criada_em"]).date()
        base = next((b["c"] for b in bova if dt.date.fromtimestamp(b["t"]) >= desde), None)
        ibov = round((bova[-1]["c"] / base - 1) * 100, 2) if base else None
    except dados.SemDados:
        ibov = None
    desde = dt.datetime.fromtimestamp(e["criada_em"]).date()
    return {"carteira": e, "estatisticas": carteira.estatisticas(), "ideias": carteira.ideias(30),
            "ordens": carteira.ordens(40), "fechadas": carteira.posicoes(abertas=False)[:40], "curva": carteira.curva(),
            "comparar": {"bova11": ibov, "cdi": dados.cdi_acumulado(desde), "desde": desde.isoformat()},
            "juros": dados.juros(), "brapi": {**dados.uso_brapi(), "token": dados.tem_token()},
            "config": {k: v for k, v in cfg.items()}, "regras": risco.regras(cfg.get("regras")),
            "estado": {k: ESTADO[k] for k in ("fase", "progresso", "erro", "ultima", "eventos", "desde")},
            "equipe": equipe(), "relatorio": relatorio()}

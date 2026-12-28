"""Processa a fila de trabalhos em segundo plano, um por vez.

Um por vez de propósito: o modelo local ocupa a placa de vídeo inteira, e o
Claude Code consome o limite da assinatura. Dois ao mesmo tempo só fariam os
dois andarem mais devagar.
"""
from __future__ import annotations

import contextlib
import sys
import threading
from typing import Callable, Optional

from . import executor, store

_lock = threading.Lock()
_thread: Optional[threading.Thread] = None
_avisar: Callable[[str], None] = lambda msg: None

# Ligado pelo servidor MCP, cuja saída padrão é o canal com o Claude.
SAIDA_PARA_STDERR = False


def _notificar(titulo: str, texto: str, tipo: str, t: dict) -> None:
    if tipo == "aprovacao":                   # também no seu WhatsApp, com como aprovar ou pedir ajuste
        try:
            from haizen import aprovacao_whatsapp
            aprovacao_whatsapp.avisar_entrega(store.trabalho(t["id"]) or t)
        except Exception as e:  # noqa: BLE001
            print(f"[HAIZEN] aprovação no WhatsApp: {e}")
    try:
        from . import notificar
        notificar.avisar(titulo, texto, tipo, f"#/agentes/{t['id']}")
    except Exception as e:  # noqa: BLE001 - o aviso nunca trava a fila
        print(f"[HAIZEN] aviso não saiu: {e}", file=sys.stderr)


def _rodar() -> None:
    global _thread
    try:
        while True:
            if pausado_manual():                  # fila pausada por você: termina aqui, sem pegar o próximo
                with _lock:
                    _thread = None
                return
            eco = _economia()
            filtro = (tuple(eco["segurar"]), eco["so_urgentes"])
            t = store.pegar_proximo(*filtro)
            if t is None:
                # Última olhada com a trava: um trabalho criado agora mesmo ou
                # é pego aqui, ou encontra _thread vazio e inicia outro worker.
                with _lock:
                    t = store.pegar_proximo(*filtro)
                    if t is None:
                        _thread = None
                        if eco["modo"] != "normal" and store.pegar_contagem_fila():
                            _reolhar(eco)          # há trabalho segurado: olha de novo mais tarde
                        return
            try:
                desvio = (contextlib.redirect_stdout(sys.stderr) if SAIDA_PARA_STDERR
                          else contextlib.nullcontext())
                with desvio:
                    arq = executor.executar(t)
                if arq is None:                   # o agente parou para perguntar
                    _avisar(f"{t.get('titulo') or t['agente']} tem uma pergunta para você.")
                    _notificar("Um agente tem uma pergunta", f"{t.get('titulo') or t['agente']}: "
                               f"{(store.trabalho(t['id']) or {}).get('pergunta', '')[:160]}", "pergunta", t)
                    continue
                if t.get("projeto_id"):
                    from . import servicos
                    servicos.apos_entrega(t)
                    feito = store.trabalho(t["id"]) or {}
                    if feito.get("status") == "aguardando_aprovacao":
                        _avisar(f"Etapa \"{t.get('titulo') or t['agente']}\" do projeto {t['projeto_id']} pronta para sua aprovação.")
                        _notificar("Pronto para aprovar", t.get("titulo") or t["agente"], "aprovacao", t)
                else:
                    _avisar(f"Trabalho {t['id']} ({t['agente']}) pronto para aprovação: {arq.name}")
                    _notificar("Pronto para aprovar", t.get("titulo") or t["agente"], "aprovacao", t)
            except (Exception, SystemExit) as e:          # as ferramentas de produção saem com sys.exit: sem isto a fila morria calada
                from . import uso
                if isinstance(e, executor.Cancelado):
                    if store.trabalho(t["id"]) is not None:
                        store.atualizar(t["id"], status="erro", erro=CANCELADO_MARCA + " O que já foi feito "
                                        "ficou na pasta; 'Tentar de novo' continua de onde parou.")
                    _avisar(f"Trabalho {t['id']} cancelado.")
                    if pausado_manual():
                        with _lock:
                            _thread = None
                        return
                    continue
                if store.trabalho(t["id"]) is None:
                    # Apagado enquanto rodava: nada a marcar. Segue a fila (antes o worker morria aqui).
                    print(f"[HAIZEN] Trabalho {t['id']} foi apagado durante a execução; seguindo a fila.")
                    continue
                if uso.e_limite(str(e)):
                    # Limite do Claude: os próximos falhariam igual. Para a fila e
                    # volta sozinho quando o limite liberar.
                    quando = uso.volta_em(str(e))
                    store.atualizar(t["id"], status="erro",
                                    erro=f"{LIMITE_MARCA} volta sozinho às {_hora(quando)}. ({e})"[:500])
                    _avisar(f"O Claude chegou ao limite. A fila volta sozinha às {_hora(quando)}.")
                    agendar_retomada(quando)
                    with _lock:
                        _thread = None
                    return
                if executor.AVISO_LOGIN in str(e) or executor._erro_de_login(str(e)):
                    # Sem login, os próximos falhariam igual: a fila espera em vez de queimar um por um.
                    store.atualizar(t["id"], status="erro", erro=f"{LOGIN_MARCA} {executor.AVISO_LOGIN}"[:500])
                    _avisar("O Claude do servidor perdeu o login. A fila espera e volta sozinha quando você conectar.")
                    _notificar("Conecte o Claude de novo", executor.AVISO_LOGIN, "erro", t)
                    esperar_login()
                    with _lock:
                        _thread = None
                    return
                if isinstance(e, executor.TempoEsgotado):
                    atual = store.trabalho(t["id"]) or {}
                    n = int(atual.get("interrupcoes") or 0) + 1
                    if atual.get("retomar") and n <= executor.MAX_INTERRUPCOES:
                        store.atualizar(t["id"], status="na_fila", interrupcoes=n,
                                        observacao=f"Passou do tempo da rodada {n} vez(es); continua de onde parou.")
                        _avisar(f"{t.get('titulo') or t['agente']} é longo: continua de onde parou (rodada {n + 1}).")
                        continue
                    store.atualizar(t["id"], status="erro", interrupcoes=n,
                                    erro=(f"Passou do tempo {n} vezes seguidas. O que já foi feito está na pasta; "
                                          f"'Tentar de novo' continua de onde parou. ({e})")[:500])
                    _avisar(f"Trabalho {t['id']} ({t['agente']}) passou do tempo {n} vezes.")
                    _notificar("Um trabalho travou", f"{t.get('titulo') or t['agente']}: passou do tempo {n} vezes",
                               "erro", t)
                    continue
                store.atualizar(t["id"], status="erro", erro=f"{type(e).__name__}: {e}"[:500])
                _avisar(f"Trabalho {t['id']} ({t['agente']}) falhou: {e}")
                _notificar("Um trabalho travou", f"{t.get('titulo') or t['agente']}: {e}"[:200], "erro", t)
    except BaseException:
        with _lock:
            _thread = None
        raise                                     # o vigia (_vigiar_fila) liga a fila de novo


_vigia_fila: dict = {"thread": None}


def vigiar_fila(intervalo: float = 60.0) -> None:
    """Rede de segurança: há trabalho esperando, nada impede e ninguém está processando? Liga a fila."""
    def olhar():
        import time as _t
        while True:
            _t.sleep(intervalo)
            try:
                if not ocupado() and store.listar_trabalhos("na_fila", 1):
                    iniciar()
            except Exception as e:  # noqa: BLE001 - o vigia nunca para
                print(f"[HAIZEN] vigia da fila: {e}")
    if _vigia_fila["thread"] is None:
        _vigia_fila["thread"] = threading.Thread(target=olhar, name="haizen-vigia-fila", daemon=True)
        _vigia_fila["thread"].start()


LIMITE_MARCA = "Limite do Claude:"
LOGIN_MARCA = "Login do Claude:"
CANCELADO_MARCA = "Cancelado por você."


# ── pausa manual da fila (fica gravada: vale também depois de reiniciar) ─────
def _arq_pausa():
    from pathlib import Path
    from core.data_paths import data_dir
    return Path(data_dir()) / "fila_pausada"


def pausado_manual() -> bool:
    try:
        return _arq_pausa().exists()
    except OSError:
        return False


def pausar() -> dict:
    """A fila para de pegar trabalhos novos. O que está rodando continua (cancele se quiser parar)."""
    _arq_pausa().write_text("1", encoding="utf-8")
    return estado()


def retomar() -> dict:
    try:
        _arq_pausa().unlink()
    except FileNotFoundError:
        pass
    if sem_login():
        login_voltou()
    if pausado_ate():
        liberar_limite()
    iniciar()
    return estado()


def estado() -> dict:
    return {"pausada": pausado_manual(), "rodando": executor.em_execucao(), "limite_ate": pausado_ate(), "sem_login": executor.AVISO_LOGIN if sem_login() else "",
            "economia": _economia_agora(),
            "na_fila": len(store.listar_trabalhos("na_fila", 500)), "atual": _atual()}


def _atual() -> dict | None:
    """O que está rodando, desde quando e há quanto tempo dá sinal de vida."""
    tid = executor.em_execucao()
    t = store.trabalho(tid) if tid else None
    if not t:
        return None
    ultimo = 0.0
    with contextlib.suppress(Exception):
        from haizen import aovivo
        ultimo = max([p["q"] for p in aovivo.ver(tid)["passos"]] or [0.0])
    return {"id": tid, "nome": t.get("titulo") or t["agente"], "desde": float(t.get("atualizado_em") or 0), "ultimo_sinal": ultimo}


_retomada: dict = {"timer": None, "em": 0.0}


def _hora(ts: float) -> str:
    import time as _t
    return _t.strftime("%H:%M", _t.localtime(ts))


def _parou_por_fora(t: dict) -> bool:
    """Parou por limite ou login, não por defeito do trabalho."""
    import time as _t
    e = str(t.get("erro") or "")
    if e.startswith((LIMITE_MARCA, LOGIN_MARCA)):
        return True
    # versões antigas marcavam a falta de login como erro comum: só os recentes voltam
    return ("Claude Code" in e and "não está conectado" in e or executor._erro_de_login(e)) and _t.time() - float(t.get("atualizado_em") or 0) < 5 * 86400


def retomar_apos_limite() -> int:
    """Os trabalhos parados pelo limite (ou pela falta de login) voltam para a fila e ela anda de novo."""
    from . import servicos
    n = 0
    for t in store.listar_trabalhos("erro", 200):
        if _parou_por_fora(t):
            with contextlib.suppress(Exception):
                servicos.tentar_de_novo(t["id"])
                n += 1
    _retomada.update(timer=None, em=0.0)
    if n or store.listar_trabalhos("na_fila", 1):
        iniciar()
    return n


def agendar_retomada(quando: float) -> None:
    import time as _t
    if _retomada["timer"] is not None:
        _retomada["timer"].cancel()
    tm = threading.Timer(max(1.0, quando - _t.time()), retomar_apos_limite)
    tm.daemon = True
    tm.start()
    _retomada.update(timer=tm, em=quando)
    _vigiar_limite()


# ── limite que voltou antes da hora (você reiniciou o limite ou comprou uso extra) ──
_vigia: dict = {"timer": None, "cedo": 0.0}
VIGIA_S = 120.0


def _vigiar_limite(espera: float = 0) -> None:
    """Enquanto espera, confere a cada 2 min se o Claude já liberou. Só lê os números do "Seu uso"."""
    if _vigia["timer"] is not None:
        _vigia["timer"].cancel()
    tm = threading.Timer(espera or VIGIA_S, _conferir_limite)
    tm.daemon = True
    tm.start()
    _vigia["timer"] = tm


def _conferir_limite() -> None:
    import time as _t
    if not pausado_ate():
        return
    livre = False
    # retomou cedo e bateu no limite de novo: espera 15 min antes de acreditar nos números outra vez
    if _t.time() - _vigia["cedo"] > 900:
        try:
            from haizen import assinatura
            nums = assinatura.limites(forcar=True)
            livre = assinatura.liberado(nums)
            if not livre and (nums.get("velho") or not nums.get("ok")) and _t.time() - _vigia.get("prova", 0) > 600:
                _vigia["prova"] = _t.time()       # sem os números: pergunta uma palavra ao Claude (no limite, ele só recusa)
                livre = _claude_responde()
        except Exception as e:  # noqa: BLE001 - sem os números, espera o horário
            print(f"[HAIZEN] conferindo o limite: {e}")
    if livre:
        _vigia["cedo"] = _t.time()
        _avisar("O Claude já liberou. Os trabalhos parados voltaram.")
        liberar_limite()
    else:
        _vigiar_limite()


def _claude_responde() -> bool:
    from core.data_paths import data_dir
    from pathlib import Path
    try:
        return bool(executor.rodar_claude(["-p", "Responda só: ok", "--output-format", "json", "--permission-mode", "dontAsk", "--model", "haiku"],
                                          "ok", Path(data_dir()) / "prova", 90, origem="qualidade", referencia="limite liberou?").get("result"))
    except Exception:  # noqa: BLE001
        return False


def motivo_parado(t: dict) -> dict | None:
    """Por que este trabalho não está andando (para a tela não dizer só "Na fila")."""
    limite = str(t.get("erro") or "").startswith(LIMITE_MARCA)
    login = str(t.get("erro") or "").startswith(LOGIN_MARCA)
    if t.get("status") != "na_fila" and not (t.get("status") == "erro" and (limite or login)):
        return None
    if login or sem_login():
        return {"texto": executor.AVISO_LOGIN}
    if pausado_manual():
        return {"texto": "A fila está pausada."}
    if pausado_ate():
        return {"texto": f"Esperando o limite do Claude. Volta às {_hora(pausado_ate())}, ou antes se ele liberar."}
    if limite:
        return {"texto": "Parou no limite do Claude."}
    eco = _economia_agora()
    if not t.get("urgente") and (eco.get("modo") == "so_urgentes" or t.get("agente") in (eco.get("segurar") or [])):
        return {"texto": f"Modo econômico. {eco.get('motivo') or ''}".strip()}
    if executor.em_execucao():
        return {"texto": "Esperando o trabalho atual terminar."}
    return {"texto": "Na fila, começa em instantes."}


def rodar_agora(tid: int) -> dict:
    """Você mandou: passa na frente, sem esperar horário de limite, pausa nem modo econômico."""
    from . import servicos
    t = store.trabalho(int(tid))
    if t is None:
        raise KeyError(f"não existe o trabalho {tid}")
    if t["status"] == "erro":
        servicos.tentar_de_novo(t["id"])
    elif t["status"] != "na_fila":
        raise ValueError("este trabalho não está parado na fila")
    store.atualizar(t["id"], urgente=1)
    if sem_login():
        login_voltou()
    if pausado_ate():
        liberar_limite()
    retomar()
    return store.trabalho(t["id"])


def marcar_urgente(tid: int, urgente: bool = True) -> tuple[dict, str]:
    """(trabalho, o que vai acontecer). Urgente tenta rodar já, mesmo com a fila esperando limite ou login;
    só não passa por cima da pausa que você mesmo ligou nem interrompe o que está rodando."""
    t = store.trabalho(int(tid))
    if t is None:
        raise KeyError(f"não existe o trabalho {tid}")
    if not urgente:
        t = store.atualizar(t["id"], urgente=0)
        iniciar()
        return t, "Voltou para a ordem normal."
    if t["status"] == "esperando":
        return store.atualizar(t["id"], urgente=1), "Marcado como urgente, mas ele depende de uma etapa anterior: aprove ou termine a etapa anterior para ele começar."
    parado = t["status"] == "erro" and _parou_por_fora(t)
    if t["status"] != "na_fila" and not parado:
        return store.atualizar(t["id"], urgente=1), ""
    if pausado_manual():
        return store.atualizar(t["id"], urgente=1), "Marcado como urgente, mas a fila está pausada: toque em Retomar fila na tela Agentes."
    atual = executor.em_execucao()
    if atual:
        t = store.atualizar(t["id"], urgente=1)
        nome = (store.trabalho(atual) or {}).get("titulo") or f"trabalho {atual}"
        return t, f"É o próximo: começa quando \"{nome}\" terminar. Para começar já, cancele esse (dá para continuar depois com Tentar de novo)."
    return rodar_agora(t["id"]), "Urgente: começando agora."


def liberar_limite() -> int:
    """Para de esperar o horário e retoma já o que o limite parou."""
    if _retomada["timer"] is not None:
        _retomada["timer"].cancel()
    _retomada.update(timer=None, em=0.0)
    with contextlib.suppress(Exception):
        from haizen import uso
        uso.limpar_limite()
    with contextlib.suppress(Exception):
        from haizen import assinatura
        assinatura.esquecer()                     # os 100% guardados seguravam a fila no modo econômico
    return retomar_apos_limite()


def pausado_ate() -> float:
    import time as _t
    return _retomada["em"] if _retomada["em"] > _t.time() else 0.0


# ── login do Claude caiu: a fila espera e volta quando ele estiver conectado ──
_login: dict = {"timer": None, "desde": 0.0, "arquivo": 0.0, "prova": 0.0}


def _login_mudou_em() -> float:
    try:
        from haizen import assinatura
        return assinatura._arquivo_login().stat().st_mtime
    except OSError:
        return 0.0


def sem_login() -> bool:
    return bool(_login["desde"])


def esperar_login(espera: float = 20.0) -> None:
    import time as _t
    if not _login["desde"]:
        _login.update(desde=_t.time(), arquivo=_login_mudou_em(), prova=_t.time())
    if _login["timer"] is not None:
        _login["timer"].cancel()
    tm = threading.Timer(espera, _conferir_login)
    tm.daemon = True
    tm.start()
    _login["timer"] = tm


def _conferir_login() -> None:
    """Só pergunta ao Claude quando o login foi regravado (você conectou) ou a cada 10 minutos."""
    import time as _t
    if not sem_login():
        return
    mudou = _login_mudou_em()
    if mudou == _login["arquivo"] and _t.time() - _login["prova"] < 600:
        return esperar_login()
    _login.update(arquivo=mudou, prova=_t.time())
    executor._SEM_LOGIN["ate"] = 0.0
    if _claude_responde():
        _avisar("O Claude voltou a responder. Os trabalhos parados voltaram.")
        login_voltou()
    else:
        esperar_login()


def login_voltou() -> int:
    if _login["timer"] is not None:
        _login["timer"].cancel()
    _login.update(timer=None, desde=0.0)
    executor._SEM_LOGIN["ate"] = 0.0
    return 0 if pausado_ate() else retomar_apos_limite()


_reolhada: dict = {"timer": None}
_ultima_eco: dict = {"modo": "normal"}


def _economia() -> dict:
    """A decisão do modo econômico (nunca derruba a fila: na dúvida, normal)."""
    try:
        from haizen import economia
        d = economia.decisao()
    except Exception as e:  # noqa: BLE001
        print(f"[HAIZEN] modo econômico: {e}")
        d = {"modo": "normal", "segurar": [], "so_urgentes": False, "motivo": "", "ate": 0}
    if d["modo"] != _ultima_eco.get("modo") and d["modo"] != "normal":
        _avisar(f"Modo econômico: {d['motivo']}")
    _ultima_eco.clear(); _ultima_eco.update(d)
    return d


def _economia_agora() -> dict:
    try:
        from haizen import economia
        d = economia.decisao()
    except Exception:  # noqa: BLE001
        d = dict(_ultima_eco)
    return {k: d.get(k) for k in ("modo", "motivo", "segurar", "ate")}


def _reolhar(eco: dict) -> None:
    """Com trabalhos segurados, a fila volta a olhar o limite a cada 10 min (ou quando a janela reiniciar)."""
    import time as _t
    espera = 600.0
    if eco.get("ate"):
        espera = min(espera, max(60.0, eco["ate"] - _t.time() + 30))
    if _reolhada["timer"] is not None:
        _reolhada["timer"].cancel()
    tm = threading.Timer(espera, iniciar)
    tm.daemon = True
    tm.start()
    _reolhada["timer"] = tm


def iniciar(avisar: Callable[[str], None] | None = None) -> bool:
    """Garante que há alguém processando a fila. Devolve True se começou agora."""
    global _thread, _avisar
    if avisar:
        _avisar = avisar
    if pausado_ate() or pausado_manual() or sem_login():  # sem login também espera; limite do Claude ou pausa sua: a retomada liga a fila
        return False
    with _lock:
        if _thread is not None and _thread.is_alive():
            return False
        _thread = threading.Thread(target=_rodar, name="haizen-worker", daemon=True)
        _thread.start()
        return True


def ocupado() -> bool:
    return _thread is not None and _thread.is_alive()

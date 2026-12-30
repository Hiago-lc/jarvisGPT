"""Servidor da central: só biblioteca padrão, só no seu PC (127.0.0.1).

Proteções, porque um site qualquer aberto no navegador pode tentar falar com
um servidor em localhost:
  - toda chamada /api exige o cabeçalho X-Central, que uma página de outro
    site não consegue enviar sem a permissão do servidor (que não é dada);
  - o cabeçalho Host precisa ser localhost/127.0.0.1 (contra "DNS rebinding").
"""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from haizen import agentes, servicos, store, worker
from haizen.central import dados

ESTATICOS = Path(__file__).resolve().parent / "static"
PORTA = int(os.environ.get("HAIZEN_CENTRAL_PORTA", "8765"))
_HOSTS = {"127.0.0.1", "localhost"}
# Pelo Tailscale ("tailscale serve"), o pedido chega com o nome do PC na sua
# rede privada, que sempre termina em .ts.net. O servidor continua preso a
# 127.0.0.1: só o próprio Tailscale, rodando neste PC, consegue repassar.
_SUFIXOS_HOST = (".ts.net",)
_TIPOS = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
          ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml",
          ".png": "image/png", ".ico": "image/x-icon", ".json": "application/json",
          ".webmanifest": "application/manifest+json", ".woff2": "font/woff2", ".txt": "text/plain; charset=utf-8"}


# ── versão do código que está rodando ───────────────────────────────────────
# Uma cópia do Atlas que iniciou com o Windows fica rodando escondida com o
# código daquele momento. Comparando as datas dos arquivos, a página avisa que
# há uma versão nova no disco e oferece reiniciar.
RAIZ = Path(__file__).resolve().parents[2]
_PASTAS_CODIGO = ("haizen", "actions", "plugins", "core", "providers", "memory")


def _arquivos_de_codigo() -> dict[str, float]:
    datas = {}
    for pasta in _PASTAS_CODIGO:
        for arq in (RAIZ / pasta).rglob("*"):
            if arq.suffix in (".py", ".js", ".css", ".html") and "__pycache__" not in arq.parts:
                try:
                    datas[str(arq)] = arq.stat().st_mtime
                except OSError:
                    pass
    for nome in ("jarvis_web.py", "start_local.py"):
        try:
            datas[str(RAIZ / nome)] = (RAIZ / nome).stat().st_mtime
        except OSError:
            pass
    return datas


def versao_no_disco() -> float:
    return max(_arquivos_de_codigo().values(), default=0.0)


# Só conta mudança em arquivo que JÁ existia quando o Atlas abriu: um script
# solto que alguém (ou um agente) grave na pasta não é versão nova. Uma
# atualização de verdade sempre altera arquivos que já existiam.
_CODIGO_INICIAL = _arquivos_de_codigo()
VERSAO_INICIAL = max(_CODIGO_INICIAL.values(), default=0.0)
# Definido por jarvis_web.py: como iniciar de novo. Sem ele (central aberta
# pela janela antiga), a página não oferece reiniciar.
COMANDO_REINICIO: list[str] | None = None


def desatualizado() -> bool:
    agora = _arquivos_de_codigo()
    return any(agora.get(arq, data) > data + 1 for arq, data in _CODIGO_INICIAL.items())


def reiniciar() -> None:
    """Abre uma cópia nova (que espera a porta liberar) e encerra esta."""
    import subprocess
    import time
    if not COMANDO_REINICIO:
        raise ValueError("Esta central não foi aberta pelo jarvis_web.py; feche e abra de novo.")

    def _trocar():
        time.sleep(0.5)                       # deixa a resposta chegar à página
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.executable.lower().endswith("pythonw.exe") else 0
        subprocess.Popen(COMANDO_REINICIO, cwd=str(RAIZ), creationflags=flags)
        parar()
        os._exit(0)
    threading.Thread(target=_trocar, daemon=True).start()


def _trabalho(t: dict, com_entrega: bool = False) -> dict:
    out = dict(t)
    out.pop("sessao", None)
    cli = store.cliente_por_id(t["cliente_id"])
    out["cliente_nome"] = cli["nome"] if cli else None
    if com_entrega and t.get("arquivo"):
        try:
            out["entrega"] = Path(t["arquivo"]).read_text(encoding="utf-8")
        except OSError:
            out["entrega"] = None
    return out


def _projeto(p: dict) -> dict:
    etapas = store.trabalhos_do_projeto(p["id"])
    cli = store.cliente_por_id(p["cliente_id"])
    validas = [t for t in etapas if t["status"] != "rejeitado"]
    if any(t["agente"] != "gerente" for t in validas):
        validas = [t for t in validas if t["agente"] != "gerente"]   # o plano já virou etapas
    feitas = sum(1 for t in validas if t["status"] == "aprovado")
    return {**p, "cliente_nome": cli["nome"] if cli else None,
            "situacao": servicos.situacao_projeto(etapas),
            "progresso": [feitas, len(validas)],
            "etapas": [{k: t[k] for k in ("id", "agente", "titulo", "status", "etapa", "aprovacao", "executor")}
                       for t in validas]}


_ATIVIDADE: dict[int, tuple[float, str]] = {}
_ATIVIDADES = (  # (onde/qual arquivo mudou por último, o que o agente está fazendo)
    (lambda r, s: "decupagem" in r, "estudando a referência"),
    (lambda r, s: "referencias" in r or "pinterest" in r, "pesquisando referências"),
    (lambda r, s: "quadros-qa" in r, "revisão de qualidade"),
    (lambda r, s: "quadros-motion" in r or "medidas" in r, "conferindo a peça"),
    (lambda r, s: s in {".mp3", ".wav"} or "narra" in r, "gravando a narração"),
    (lambda r, s: r.endswith(("direcao.md", "roteiro.txt", "roteiro-motion.md", "decupagem.md")), "definindo o conceito"),
    (lambda r, s: s in {".html", ".css", ".js", ".tsx", ".jsx"}, "montando a peça"),
    (lambda r, s: s in {".mp4", ".mov", ".webm"}, "renderizando o vídeo"),
    (lambda r, s: s == ".pdf", "gerando o PDF"),
    (lambda r, s: s in {".png", ".jpg", ".jpeg", ".webp"} and "/" not in r, "exportando a peça"),
    (lambda r, s: s in {".png", ".jpg", ".jpeg", ".webp"}, "tratando imagens"),
    (lambda r, s: s in {".csv", ".xlsx", ".docx", ".pptx"}, "montando o documento"),
)


def atividade(t: dict) -> str:
    """O que o agente está fazendo agora, deduzido (só leitura) do arquivo mais recente na pasta do
    trabalho. Guardado por 20 s: a tela consulta a cada 3 s e a pasta pode estar no Drive."""
    import time as _t
    agora = _t.time()
    em_cache = _ATIVIDADE.get(t["id"])
    if em_cache and agora - em_cache[0] < 20:
        return em_cache[1]
    texto = "trabalhando"
    pasta = Path(t.get("pasta") or "")
    if t.get("pasta") and pasta.is_dir():
        mais_novo, quando, vistos = None, 0.0, 0
        try:
            for raiz, dirs, arqs in os.walk(pasta):
                dirs[:] = [d for d in dirs if not d.startswith(".") and d not in {"node_modules", "__pycache__"}]
                if Path(raiz).relative_to(pasta).parts.__len__() > 3:
                    dirs[:] = []
                for a in arqs:
                    vistos += 1
                    if vistos > 600:
                        break
                    try:
                        m = (Path(raiz) / a).stat().st_mtime
                    except OSError:
                        continue
                    if m > quando:
                        mais_novo, quando = Path(raiz) / a, m
                if vistos > 600:
                    break
        except OSError:
            pass
        if mais_novo and agora - quando < 15 * 60:
            rel = mais_novo.relative_to(pasta).as_posix().lower()
            texto = next((frase for teste, frase in _ATIVIDADES if teste(rel, mais_novo.suffix.lower())), texto)
        elif not mais_novo:
            texto = "lendo o pedido"
    _ATIVIDADE[t["id"]] = (agora, texto)
    return texto


def escritorio() -> dict:
    """Quem está fazendo o quê agora: a tela Escritório se monta com isto."""
    recentes = store.listar_trabalhos(None, 300)
    projetos = {p["id"]: p["titulo"] for p in store.listar_projetos(100)}
    clientes: dict = {}

    def cliente(cid):
        if cid not in clientes:
            c = store.cliente_por_id(cid)
            clientes[cid] = c["nome"] if c else None
        return clientes[cid]

    def resumo(t):
        return {"id": t["id"], "titulo": t.get("titulo") or "", "pedido": t["pedido"][:220],
                "pergunta": (t.get("pergunta") or "")[:300] if t["status"] == "aguardando_resposta" else "",
                "status": t["status"], "cliente": cliente(t["cliente_id"]),
                "projeto": projetos.get(t.get("projeto_id")), "atualizado_em": t["atualizado_em"]}
    saida = []
    for a in agentes.listar():
        meus = [t for t in recentes if t["agente"] == a.nome]
        atual = next((t for t in meus if t["status"] == "executando"), None)
        fila = [t for t in meus if t["status"] == "na_fila"]
        esperando = [t for t in meus if t["status"] == "esperando"]
        aprovar = [t for t in meus if t["status"] in ("aguardando_aprovacao", "aguardando_resposta")]
        # Só o erro mais recente conta: depois de um trabalho bem feito, ele some.
        erro = meus[0] if meus and meus[0]["status"] == "erro" else None
        estado = ("trabalhando" if atual else "esperando_voce" if aprovar else "erro" if erro
                  else "na_fila" if fila else "livre")
        ultimo = next((t for t in meus if t["status"] in ("aprovado", "aguardando_aprovacao")), None)
        saida.append({**a.resumo(), "estado": estado,
                      "atual": resumo(atual) | {"atividade": atividade(atual), "criado_em": atual.get("criado_em")}
                      if atual else None,
                      "proximo": resumo(fila[-1]) if fila else None,
                      "aprovar": [resumo(t) for t in aprovar[:5]],
                      "erro": resumo(erro) | {"erro": erro["erro"][:200]} if erro else None,
                      "ultimo": resumo(ultimo) if ultimo else None,
                      "fila": len(fila), "esperando": len(esperando)})
    return {"agentes": saida, "trabalhando": worker.ocupado(), "fila_pausada": worker.pausado_manual(),

            "projetos": [_projeto(p) for p in store.listar_projetos(12)]}


def _raiz_clientes() -> Path | None:
    from haizen.central import claude_cerebro
    r = claude_cerebro.raiz_clientes()
    if r and r.is_dir():
        return r
    base = os.environ.get("HAIZEN_RAIZ_DRIVE")
    for c in ([Path(base) / "CLIENTES"] if base else []) + [Path("G:/Meu Drive/CLIENTES")]:
        if c.is_dir():
            return c
    return None


def _pastas_novas() -> dict:
    """Pastas em CLIENTES que ainda não estão cadastradas (ex.: a pasta de um cliente novo)."""
    raiz = _raiz_clientes()
    if not raiz:
        return {"raiz": "", "pastas": []}
    cadastradas = {str(Path(m["pasta"]).resolve()) for m in store.marcas() if m.get("pasta")}
    novas = [{"nome": d.name, "pasta": str(d)} for d in sorted(raiz.iterdir(), key=lambda x: x.name)
             if d.is_dir() and str(d.resolve()) not in cadastradas and not d.name.startswith(".")]
    return {"raiz": str(raiz), "pastas": novas}


def _nova_pasta_de_cliente(c: dict) -> dict:
    """Liga um cliente a uma pasta do Drive: uma que já existe (pasta) ou uma nova criada agora
    ("NN - Nome", com o próximo número)."""
    import re
    cid = int(c.get("cliente_id") or 0) or None
    cli = store.cliente_por_id(cid) if cid else None
    pasta = str(c.get("pasta") or "").strip()
    raiz = _raiz_clientes()
    if not pasta:
        if not raiz:
            raise ValueError("não achei a pasta CLIENTES no Drive")
        nome = str(c.get("nome") or (cli or {}).get("nome") or "").strip()
        if not nome:
            raise ValueError("diga o nome da pasta")
        nums = [int(m.group(1)) for d in raiz.iterdir() if d.is_dir() and (m := re.match(r"^(\d+)\s*-", d.name))]
        limpo = re.sub(r'[<>:"/\\|?*]', " ", nome).strip()
        destino = raiz / f"{(max(nums) + 1) if nums else 1:02d} - {limpo}"
        destino.mkdir(parents=False, exist_ok=True)
        pasta = str(destino)
    p = Path(pasta)
    if not p.is_dir():
        raise ValueError("essa pasta não existe no Drive")
    if raiz and raiz.resolve() not in p.resolve().parents:
        raise ValueError("a pasta precisa estar dentro de CLIENTES")
    nome_marca = re.sub(r"^\d+\s*-\s*", "", p.name).strip() or p.name
    with store.conexao() as con:
        atual = con.execute("SELECT id FROM marcas WHERE pasta=? OR chave=?", (str(p), store.chave(nome_marca))).fetchone()
        if atual:
            con.execute("UPDATE marcas SET pasta=?, cliente_id=COALESCE(?, cliente_id) WHERE id=?",
                        (str(p), cid, atual["id"]))
            mid = atual["id"]
        else:
            mid = con.execute("INSERT INTO marcas(nome, chave, pasta, cliente_id) VALUES(?,?,?,?)",
                              (nome_marca, store.chave(nome_marca), str(p), cid)).lastrowid
    return {"ok": True, "id": mid, "nome": nome_marca, "pasta": str(p)}


def _abrir_pasta(caminho: str) -> dict:
    """No PC abre no Explorer/programa padrão. No servidor devolve o link do Drive para o navegador."""
    from haizen.central import drive_link
    p = Path(caminho)
    if drive_link.ativo():
        return {"ok": True, "url": drive_link.link(p)}
    if not p.exists():
        raise ValueError("a pasta não existe mais neste PC")
    if sys.platform == "win32":
        os.startfile(str(p))  # noqa: S606 - abre no Explorer
    elif sys.platform == "darwin":
        import subprocess
        subprocess.Popen(["open", str(p)])
    else:
        import subprocess
        subprocess.Popen(["xdg-open", str(p)])


class _Handler(BaseHTTPRequestHandler):
    server_version = "CentralHAIZEN"

    def log_message(self, fmt, *args):  # silencioso no console do Atlas
        pass

    # ── respostas ───────────────────────────────────────────────────────────
    def _json(self, obj, status=HTTPStatus.OK):
        corpo = json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(corpo)

    def _erro(self, status, msg):
        self._json({"erro": msg}, status)

    def _bruto(self, limite: int = 8_000_000) -> bytes:
        n = int(self.headers.get("Content-Length") or 0)
        if n > limite:
            raise ValueError("pedido grande demais")
        return self.rfile.read(n) if n else b""

    def _corpo(self) -> dict:
        bruto = self._bruto(2_000_000)
        return json.loads(bruto.decode("utf-8") or "{}") if bruto else {}

    def _binario(self, corpo: bytes, tipo: str, nome: str = ""):
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", tipo)
        if nome:
            from urllib.parse import quote
            self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{quote(nome)}")
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(corpo)

    def _host_ok(self) -> bool:
        from haizen.central import acesso
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
        if acesso.ativo() and host == acesso.host_publico():
            return True
        return host in _HOSTS or host.endswith(_SUFIXOS_HOST)

    # ── login (só no modo servidor) ─────────────────────────────────────────
    def _redirecionar(self, destino: str, cookie: str = ""):
        self.send_response(HTTPStatus.FOUND)
        self.send_header("Location", destino)
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _pagina(self, corpo: bytes, status=HTTPStatus.OK):
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(corpo)

    def _login(self, url) -> bool:
        """True se o pedido já foi respondido (página de login, retorno do Google, sem sessão)."""
        from haizen.central import acesso
        if not acesso.ativo():
            return False
        q = {k: v[-1] for k, v in parse_qs(url.query).items()}
        token = acesso.token_do_cookie(self.headers.get("Cookie"))
        if url.path == "/entrar":
            self._pagina(acesso.pagina_login(volta=q.get("volta", "")))
            return True
        if url.path == "/auth/google":
            try:
                self._redirecionar(acesso.url_login(q.get("volta", "/")))
            except RuntimeError as e:
                self._pagina(acesso.pagina_login(str(e)), HTTPStatus.SERVICE_UNAVAILABLE)
            return True
        if url.path == "/auth/google/retorno":
            try:
                if q.get("error"):
                    raise ValueError("o login foi cancelado")
                novo, volta = acesso.concluir(q.get("state", ""), q.get("code", ""))
                self._redirecionar(volta, acesso.cookie(novo))
            except (ValueError, PermissionError, RuntimeError) as e:
                self._pagina(acesso.pagina_login(str(e)), HTTPStatus.FORBIDDEN)
            return True
        if url.path == "/sair":
            acesso.encerrar(token)
            self._redirecionar("/entrar", acesso.cookie("", apagar=True))
            return True
        if url.path in ("/icone.svg", "/manifest.webmanifest", "/icone-192.png", "/icone-512.png"):
            return False
        if url.path in ("/termos", "/privacidade"):     # exigidas pelo TikTok para aprovar o app: públicas
            from haizen.social import paginas
            self._pagina(paginas.html(url.path.strip("/")).encode("utf-8"))
            return True
        if url.path == "/saude":                    # monitor externo (UptimeRobot): sem login, sem detalhes
            from haizen import vigia
            corpo, cod = vigia.saude_publica()
            self._json(corpo, HTTPStatus(cod))
            return True
        if acesso.sessao(token) or acesso.interno(self.headers.get(acesso.CABECALHO_INTERNO)):
            return False
        if url.path.startswith("/api/"):
            self._json({"erro": "faça login de novo", "login": "/entrar"}, HTTPStatus.UNAUTHORIZED)
        else:
            self._redirecionar("/entrar")
        return True

    # ── roteamento ──────────────────────────────────────────────────────────
    def do_GET(self):
        self._rotear("GET")

    def do_POST(self):
        self._rotear("POST")

    def do_PATCH(self):
        self._rotear("PATCH")

    def do_DELETE(self):
        self._rotear("DELETE")

    def _rotear(self, metodo: str):
        if not self._host_ok():
            return self._erro(HTTPStatus.FORBIDDEN, "host não permitido")
        url = urlparse(self.path)
        if url.path.startswith("/canva/arquivo/") and metodo == "GET":   # o Canva busca a foto daqui: público,
            return self._arquivo_canva(url)                              # só pelo token temporário
        if self._login(url):
            return
        if url.path == "/canva/retorno" and metodo == "GET":
            return self._retorno_canva(url)
        if url.path == "/oauth/google-ads" and metodo == "GET":
            return self._retorno_google_ads(url)
        if url.path == "/oauth/gmail" and metodo == "GET":
            return self._retorno_gmail(url)
        if url.path.startswith("/correio/") and metodo == "GET":       # abertos pelo navegador (quadro e download), sem o cabeçalho da API
            return self._correio_arquivo(url)
        if url.path == "/tiktok/retorno" and metodo == "GET":
            return self._retorno_tiktok(url)
        if not url.path.startswith("/api/"):
            if metodo != "GET":
                return self._erro(HTTPStatus.METHOD_NOT_ALLOWED, "método não permitido")
            return self._estatico(url.path)
        if self.headers.get("X-Central") != "1":
            return self._erro(HTTPStatus.FORBIDDEN, "cabeçalho X-Central ausente")
        q = {k: v[-1] for k, v in parse_qs(url.query).items()}
        partes = [p for p in url.path[len("/api/"):].split("/") if p]
        try:
            resultado = self._api(metodo, partes, q)
        except KeyError as e:
            return self._erro(HTTPStatus.NOT_FOUND, str(e).strip("'\""))
        except (ValueError, TypeError) as e:
            return self._erro(HTTPStatus.BAD_REQUEST, str(e))
        except Exception as e:  # noqa: BLE001
            return self._erro(HTTPStatus.INTERNAL_SERVER_ERROR, f"{type(e).__name__}: {e}")
        if resultado is _NAO_ACHOU:
            return self._erro(HTTPStatus.NOT_FOUND, "rota inexistente")
        if isinstance(resultado, _Audio):
            return self._binario(resultado.dados, "audio/wav")
        if isinstance(resultado, _Arquivo):
            return self._binario(resultado.dados, resultado.tipo, getattr(resultado, "nome", ""))
        self._json(resultado)

    def _api(self, metodo, partes, q):
        if partes == ["painel"] and metodo == "GET":
            return dados.painel(q.get("de") or dados.hoje()[:8] + "01", q.get("ate") or dados.hoje())
        if partes == ["opcoes"] and metodo == "GET":
            return dados.opcoes()
        if partes == ["agentes"] and metodo == "GET":
            return [a.resumo() for a in agentes.listar()]

        if partes and partes[0] == "trabalhos":
            return self._trabalhos(metodo, partes[1:], q)
        if partes == ["escritorio"] and metodo == "GET":
            return escritorio()
        if len(partes) == 3 and partes[0] == "aovivo" and partes[2] == "recado" and metodo == "POST":
            from haizen import recados
            c = self._corpo()
            return recados.enviar(int(partes[1]), str(c.get("texto") or ""), c.get("anexos") or [])
        if partes and partes[0] == "aovivo" and metodo == "GET":
            from haizen import aovivo
            if len(partes) == 1:
                return aovivo.listar()
            if len(partes) == 2:
                return aovivo.ver(int(partes[1]))
            return _Arquivo(aovivo.quadro(int(partes[1]), int(partes[2])).read_bytes(), "image/jpeg")
        if partes and partes[0] == "repertorio":
            return self._repertorio(metodo, partes[1:], q)
        if partes and partes[0] == "canva":
            return self._canva(metodo, partes[1:])
        if partes and partes[0] == "skills":
            from haizen import skills
            if len(partes) == 1 and metodo == "GET":
                return skills.estado()
            if partes[1:] == ["instalar"] and metodo == "POST":
                skills.instalar_em_segundo_plano(self._corpo().get("nomes") or None)
                return {**skills.estado(), "instalando": True}
            if partes[1:] == ["agente"] and metodo == "POST":
                c = self._corpo()
                skills.definir(str(c.get("agente") or ""), [str(x) for x in (c.get("skills") or [])])
                return skills.estado()
            if len(partes) == 2 and metodo == "DELETE":
                return skills.remover(partes[1])
        if partes and partes[0] == "projetos":
            return self._projetos(metodo, partes[1:], q)
        if partes and partes[0] == "jarvis":
            return self._jarvis(metodo, partes[1:], q)
        if partes and partes[0] == "correio":
            return self._correio(metodo, partes[1:], q)
        if partes and partes[0] == "nero":
            from haizen import nero
            rota = partes[1] if len(partes) == 2 else ""
            if rota == "estado" and metodo == "GET":
                return nero.estado()
            if metodo == "POST" and rota in ("chamada", "ferramenta", "mensagem", "anotar"):
                c = self._corpo()
                if rota == "chamada":
                    return nero.chamada(str(c.get("tela") or ""), str(c.get("retomar") or ""), int(c.get("tentativa") or 0))
                if rota == "ferramenta":
                    return nero.ferramenta(str(c.get("nome") or ""), c.get("args"))
                if rota == "mensagem":
                    return nero.mensagem(str(c.get("texto") or ""), str(c.get("tela") or ""), str(c.get("tela_texto") or ""))
                nero.anotar(str(c.get("usuario") or ""), str(c.get("nero") or ""), c.get("acoes") or [])
                return {"ok": True}
        if partes and partes[0] == "sistema":
            return self._sistema(metodo, partes[1:], q)
        if partes and partes[0] == "janela":
            return self._janela(metodo, partes[1:], q)
        if partes and partes[0] == "whatsapp":
            return self._whatsapp(metodo, partes[1:], q)
        if partes and partes[0] == "agenda":
            return self._agenda(metodo, partes[1:], q)
        if partes and partes[0] == "anexos":
            from haizen.central import anexos
            if len(partes) == 1 and metodo == "POST":
                return anexos.salvar(q.get("nome") or "arquivo", self._bruto(anexos.LIMITE))
            if partes[1:] == ["inicio"] and metodo == "POST":            # envio em pedaços (celular)
                return anexos.iniciar_envio(q.get("nome") or "arquivo", int(q.get("tamanho") or 0))
            if partes[1:] == ["parte"] and metodo in ("POST", "PUT"):
                return anexos.gravar_parte(q.get("upload", ""), int(q.get("inicio") or 0), self._bruto(anexos.PEDACO_MAX))
            if partes[1:] == ["fim"] and metodo == "POST":
                return anexos.concluir_envio(q.get("upload", ""))
            if len(partes) == 2 and metodo == "GET":
                arq = anexos.caminho(unquote(partes[1]))
                return _Arquivo(arq.read_bytes(), anexos.tipo(arq))
        if partes and partes[0] == "uso":
            from haizen import uso
            if len(partes) == 1 and metodo == "GET":
                from haizen import assinatura
                return {**uso.resumo(int(q.get("dias") or 7)), "assinatura": assinatura.limites()}
            if partes[1:] == ["assinatura"] and metodo == "GET":
                from haizen import assinatura
                return assinatura.limites(forcar=q.get("forcar") == "1")
            if partes[1:] == ["config"] and metodo == "POST":
                uso.salvar_config(self._corpo())
                return uso.resumo(7)
        if partes and partes[0] == "notificacoes":
            from haizen import notificar
            if len(partes) == 1 and metodo == "GET":
                return {"ultimo": notificar.ultimo_id(), "avisos": notificar.listar(int(q.get("desde") or 0))}
            if partes[1:] == ["lidas"] and metodo == "POST":
                notificar.marcar_lidas()
                return {"ok": True}
            if partes[1:] == ["teste"] and metodo == "POST":
                return notificar.avisar("Teste de aviso", "Se você ouviu o som e viu este aviso, está funcionando.",
                                        "info", "#/uso")
        if partes and partes[0] == "social":
            return self._social(metodo, partes[1:], q)
        if partes and partes[0] == "rotina":
            return self._rotina(metodo, partes[1:], q)
        if partes and partes[0] == "ecommerce":
            return self._ecommerce(metodo, partes[1:], q)
        if partes and partes[0] == "googleads":
            return self._googleads(metodo, partes[1:], q)
        if partes and partes[0] == "trafego":
            return self._trafego(metodo, partes[1:], q)
        if partes and partes[0] == "pc":
            return self._pc(metodo, partes[1:])

        if len(partes) == 3 and partes[0] == "clientes" and partes[2] == "ficha":
            return dados.ficha_cliente(int(partes[1]))
        if len(partes) == 3 and partes[0] == "clientes" and partes[2] == "relatorio" and metodo == "POST":
            # Relatório do mês do cliente (PDF): entra no painel para você aprovar e enviar
            from haizen import relatorio_cliente, rotina
            import datetime as _dt
            mes = str(self._corpo().get("mes") or rotina._mes_anterior(_dt.date.today()))
            return relatorio_cliente.gerar(int(partes[1]), mes)
        if len(partes) == 3 and partes[0] == "clientes" and partes[2] in ("kit", "kit.jpg"):
            # Kit da marca: montado da pasta do cliente (só leitura da pasta)
            from haizen.producao import kit
            cid = int(partes[1])
            cli = store.cliente_por_id(cid)
            marca = store.pasta_da_marca(cid, "")
            if cli is None or not marca or not Path(marca).is_dir():
                raise ValueError("ligue a pasta do cliente para montar o kit da marca")
            meta = kit.montar(Path(marca), cli["nome"], forcar=metodo == "POST")
            if partes[2] == "kit.jpg":
                return _Arquivo(Path(meta["jpg"]).read_bytes(), "image/jpeg")
            return {k: meta[k] for k in ("logos", "cores", "fontes", "manual", "pecas", "feito_em")} | \
                {"texto": Path(meta["md"]).read_text(encoding="utf-8")}
        if len(partes) == 3 and partes[0] == "clientes" and partes[2] in ("guia", "memoria"):
            # Memória do cliente (o antigo "guia da marca"): regras aprendidas com as revisões
            from haizen import memoria
            cid = int(partes[1])
            if store.cliente_por_id(cid) is None:
                raise KeyError(f"não existe o cliente {cid}")
            if metodo == "POST":
                c = self._corpo()
                item = memoria.adicionar(cid, str(c.get("nota") or c.get("texto") or ""),
                                         str(c.get("tipo") or "regra"), str(c.get("origem") or "contado ao Atlas"))
                return {"ok": True, "item": item, "guia": memoria.para_prompt(cid)}
            return {"itens": memoria.listar(cid), "guia": memoria.para_prompt(cid)}
        if len(partes) == 2 and partes[0] == "memoria" and metodo in ("POST", "DELETE"):
            from haizen import memoria
            if metodo == "DELETE":
                memoria.apagar(int(partes[1]))
                return {"ok": True}
            c = self._corpo()
            return memoria.editar(int(partes[1]), c.get("texto"), c.get("tipo"))
        if len(partes) == 3 and partes[0] == "tarefas" and partes[2] == "acessos":
            return {"acessos": dados.acessos_da_tarefa(int(partes[1]))}
        if len(partes) == 3 and partes[0] == "marcas" and partes[2] == "abrir" and metodo == "POST":
            m = dados.obter("marcas", int(partes[1]))
            if m is None:
                raise KeyError("marca não encontrada")
            return _abrir_pasta(m["pasta"])
        if partes == ["marcas", "pastas-novas"] and metodo == "GET":
            return _pastas_novas()
        if partes == ["marcas", "nova-pasta"] and metodo == "POST":
            return _nova_pasta_de_cliente(self._corpo())

        if partes and partes[0] in dados.ENTIDADES:
            ent = partes[0]
            if len(partes) == 1 and metodo == "GET":
                return dados.listar(ent, **q)
            if len(partes) == 1 and metodo == "POST":
                return dados.criar(ent, self._corpo())
            if len(partes) == 2:
                rid = int(partes[1])
                if metodo == "GET":
                    r = dados.obter(ent, rid)
                    if r is None:
                        raise KeyError("não encontrado")
                    return r
                if metodo == "PATCH":
                    return dados.atualizar(ent, rid, self._corpo())
                if metodo == "DELETE":
                    dados.apagar(ent, rid)
                    return {"ok": True}
        return _NAO_ACHOU

    def _trabalhos(self, metodo, partes, q):
        if not partes and metodo == "GET":
            return [_trabalho(t) for t in store.listar_trabalhos(q.get("status") or None,
                                                                 int(q.get("limite") or 50))]
        if partes == ["fila"] and metodo == "GET":
            return worker.estado()
        if partes == ["fila", "pausar"] and metodo == "POST":
            return worker.pausar()
        if partes == ["fila", "retomar"] and metodo == "POST":
            return worker.retomar()
        if not partes and metodo == "POST":
            c = self._corpo()
            r = servicos.delegar(c.get("agente", ""), c.get("pedido", ""), c.get("cliente", ""),
                                 anexos=c.get("anexos") or [], duas_opcoes=bool(c.get("duas_opcoes")),
                                 urgente=bool(c.get("urgente")))
            worker.iniciar()
            return {"trabalho": _trabalho(r["trabalho"]), "aviso": r["aviso"]}
        if len(partes) >= 1:
            tid = int(partes[0])
            if len(partes) == 1 and metodo == "GET":
                t = store.trabalho(tid)
                if t is None:
                    raise KeyError("trabalho não encontrado")
                return _trabalho(t, com_entrega=True)
            if len(partes) == 1 and metodo == "DELETE":
                return store.apagar_trabalho(tid)
            if len(partes) == 2 and partes[1] == "aprovar" and metodo == "POST":
                return _trabalho(servicos.aprovar(tid, self._corpo().get("observacao", "")))
            if len(partes) == 2 and partes[1] == "arquivos" and metodo == "GET":
                from haizen import executor
                t = store.trabalho(tid)
                if t is None:
                    raise KeyError("trabalho não encontrado")
                return {"pasta": t.get("pasta") or "", "arquivos": executor.arquivos_da_pasta(t.get("pasta") or "")}
            if len(partes) == 2 and partes[1] == "arquivo" and metodo == "GET":
                t = store.trabalho(tid)
                if t is None or not t.get("pasta"):
                    raise KeyError("arquivo não encontrado")
                raiz = Path(t["pasta"]).resolve()
                arq = (raiz / (q.get("nome") or "")).resolve()
                if raiz not in arq.parents or not arq.is_file():
                    raise KeyError("arquivo não encontrado")
                if arq.stat().st_size > 200_000_000:
                    raise ValueError("arquivo grande demais para mostrar aqui; abra a pasta")
                return _Arquivo(arq.read_bytes(), _TIPOS_ENTREGA.get(arq.suffix.lower(), "application/octet-stream"))
            if len(partes) == 2 and partes[1] == "abrir" and metodo == "POST":
                t = store.trabalho(tid)
                if t is None or not t.get("pasta"):
                    raise KeyError("arquivo não encontrado")
                raiz = Path(t["pasta"]).resolve()
                arq = (raiz / str(self._corpo().get("nome") or "")).resolve()
                if raiz not in arq.parents or not arq.is_file():
                    raise KeyError("arquivo não encontrado")
                return _abrir_pasta(str(arq))     # PC: programa padrão; servidor: link do Drive
            if len(partes) == 2 and partes[1] == "pasta" and metodo == "POST":
                t = store.trabalho(tid)
                if t is None or not t.get("pasta"):
                    raise ValueError("este trabalho não tem pasta de arquivos")
                return _abrir_pasta(t["pasta"])
            if len(partes) == 2 and partes[1] == "responder" and metodo == "POST":
                t = servicos.responder(tid, str(self._corpo().get("resposta") or ""))
                worker.iniciar()
                return _trabalho(t)
            if len(partes) == 2 and partes[1] == "cancelar" and metodo == "POST":
                return _trabalho(servicos.cancelar(tid))
            if len(partes) == 2 and partes[1] == "urgente" and metodo == "POST":
                # Passa na frente da fila e roda mesmo com o modo econômico segurando
                t, aviso = worker.marcar_urgente(tid, bool(self._corpo().get("urgente", True)))
                return {**_trabalho(t), "aviso": aviso}
            if len(partes) == 2 and partes[1] == "agora" and metodo == "POST":
                return _trabalho(worker.rodar_agora(tid))
            if len(partes) == 2 and partes[1] == "tentar" and metodo == "POST":
                t = servicos.tentar_de_novo(tid)
                if worker.sem_login():
                    worker.login_voltou()
                if worker.pausado_ate():              # você mandou tentar agora: não espera o horário do limite
                    worker.liberar_limite()
                worker.iniciar()
                return _trabalho(store.trabalho(tid) or t)
            if len(partes) == 2 and partes[1] == "refazer" and metodo == "POST":
                c = self._corpo()
                novo = servicos.refazer(tid, c.get("ajuste", ""), c.get("anexos") or [], recriar=bool(c.get("recriar")))
                worker.iniciar()
                return _trabalho(novo)
        return _NAO_ACHOU

    def _projetos(self, metodo, partes, q=None):
        q = q or {}
        if not partes and metodo == "GET":
            return [_projeto(p) for p in store.listar_projetos(30)]
        if not partes and metodo == "POST":
            c = self._corpo()
            r = servicos.criar_projeto(c.get("pedido", ""), c.get("cliente", ""), c.get("titulo", ""), c.get("marca", ""),
                                       c.get("anexos") or [], str(c.get("pasta_projeto") or ""))
            worker.iniciar()
            return {"projeto": _projeto(r["projeto"]), "aviso": r["aviso"]}
        if partes == ["proxima-pasta"] and metodo == "GET":
            from haizen import executor
            marca = store.pasta_da_marca(None, "", str(q.get("marca") or "")) if q.get("marca") else ""
            if not marca:
                return {"numero": None}
            prox = executor.proxima_pasta(Path(marca), "x")
            return {"numero": prox.name.split(" - ")[0], "cliente": str(marca)}
        if len(partes) == 2 and partes[1] == "pasta" and metodo == "POST":
            c = self._corpo()
            if c.get("abrir"):
                proj = store.projeto(int(partes[0]))
                if not proj or not proj.get("pasta_destino"):
                    raise ValueError("este projeto ainda não tem pasta")
                return _abrir_pasta(proj["pasta_destino"])
            return _projeto(servicos.mudar_pasta_projeto(int(partes[0]), str(c.get("marca") or ""),
                                                         str(c.get("nome") or "")))
        if len(partes) == 1:
            pid = int(partes[0])
            proj = store.projeto(pid)
            if proj is None:
                raise KeyError("projeto não encontrado")
            if metodo == "GET":
                return _projeto(proj)
            if metodo == "DELETE":
                return store.apagar_projeto(pid)
        if len(partes) == 2 and partes[1] == "complementar" and metodo == "POST":
            c = self._corpo()
            r = servicos.complementar_projeto(int(partes[0]), c.get("informacao", ""), c.get("anexos") or [],
                                              c.get("marca", ""))
            worker.iniciar()
            return r
        return _NAO_ACHOU

    def _whatsapp(self, metodo, partes, q):
        """A tela WhatsApp: ler não lidas e conversas; enviar (o clique em Enviar,
        depois da confirmação na página, é o OK do usuário)."""
        from core import whatsapp_web
        rota = partes[0] if partes else ""

        def _ou_erro(ok, code, r):
            if not ok:
                raise ValueError(r)
            return r
        if rota == "estado" and metodo == "GET":
            ok, code, r = whatsapp_web.run_op({"op": "login", "wait": 15}, timeout=75)
            if not ok:
                return {"estado": "erro", "erro": r, "imagem": ""}
            return r
        if rota == "recentes" and metodo == "GET":
            conversas = _ou_erro(*whatsapp_web.run_op({"op": "recent", "limit": 50}, timeout=90))
            for c in conversas:
                try:
                    cli = store.buscar_cliente(c["contato"])
                except Exception:  # noqa: BLE001
                    cli = None
                c["cliente"] = {"id": cli["id"], "nome": cli["nome"]} if cli else None
            return {"conversas": conversas}
        if rota == "respostas" and metodo == "GET":
            from haizen.central import whatsapp_ia
            return {"respostas": whatsapp_ia.respostas()}
        if rota == "respostas" and metodo == "POST":
            from haizen.central import whatsapp_ia
            return {"respostas": whatsapp_ia.salvar_respostas(self._corpo().get("respostas") or [])}
        if rota == "resumir" and metodo == "POST":
            from haizen.central import whatsapp_ia
            c = self._corpo()
            return {"texto": whatsapp_ia.resumir(str(c.get("contato") or ""), c.get("mensagens") or [])}
        if rota == "janela" and metodo == "POST":
            mostrar = bool(self._corpo().get("mostrar", True))
            return {"ok": bool(_ou_erro(*whatsapp_web.run_op({"op": "window", "show": mostrar}, timeout=30)))}
        if rota == "nao_lidas" and metodo == "GET":
            return {"conversas": _ou_erro(*whatsapp_web.run_op({"op": "unread"}, timeout=90))}
        if rota == "conversa" and metodo == "GET":
            contato = (q.get("contato") or "").strip()
            if not contato:
                raise ValueError("informe o contato")
            n = max(1, min(80, int(q.get("n") or 15)))
            msgs = _ou_erro(*whatsapp_web.run_op({"op": "read", "recipient": contato, "count": n}, timeout=90))
            from core import transcrever
            msgs = transcrever.com_transcricoes(msgs)
            cli = store.buscar_cliente(contato)
            return {"contato": contato, "mensagens": msgs,
                    "cliente": {"id": cli["id"], "nome": cli["nome"]} if cli else None}
        if rota == "enviar" and metodo == "POST":
            c = self._corpo()
            contato, texto = str(c.get("contato") or "").strip(), str(c.get("texto") or "").strip()
            if not contato or not texto:
                raise ValueError("informe o contato e o texto")
            _ou_erro(*whatsapp_web.run_op({"op": "send", "recipient": contato, "text": texto}, timeout=45))
            return {"ok": True}
        if rota == "enviar_confirmando" and metodo == "POST":
            # O Claude prepara; o envio só acontece quando o usuário confirma na tela.
            from haizen.central import cerebro
            c = self._corpo()
            contato, texto = str(c.get("contato") or "").strip(), str(c.get("texto") or "").strip()
            if not contato or not texto:
                raise ValueError("informe o contato e o texto")
            cerebro.ligar_confirmacoes()
            r = cerebro.executar_ferramenta("whatsapp", {"acao": "responder", "contato": contato,
                                                         "texto": texto[:4000]})
            return {"resultado": str(r), "confirmacao": cerebro.confirmacao_pendente()}
        if rota == "transcrever" and metodo == "POST":
            from core import transcrever
            c = self._corpo()
            contato, mid = str(c.get("contato") or "").strip(), str(c.get("id") or "").strip()
            if not contato or not mid:
                raise ValueError("informe o contato e a mensagem")
            return {"id": mid, "texto": transcrever.transcrever_mensagem(contato, mid)}
        if rota == "sugerir" and metodo == "POST":
            from haizen.central import whatsapp_ia
            c = self._corpo()
            return {"texto": whatsapp_ia.sugerir_resposta(str(c.get("contato") or ""), c.get("mensagens") or [],
                                                          str(c.get("pedido") or ""))}
        return _NAO_ACHOU

    def _agenda(self, metodo, partes, q):
        import datetime as _dt
        from haizen.central import atalhos
        rota = partes[0] if partes else ""
        if rota == "livre" and metodo == "GET":
            dia = _dt.date.fromisoformat(q.get("dia") or _dt.date.today().isoformat())
            return atalhos.horarios_livres(dia)
        if rota == "eventos":
            from haizen.central import agenda_web
            if len(partes) == 1 and metodo == "GET":
                return agenda_web.listar(q.get("de", ""), q.get("ate", ""))
            if len(partes) == 1 and metodo == "POST":
                return agenda_web.criar(self._corpo())
            if len(partes) == 2 and metodo == "PATCH":
                return agenda_web.editar(partes[1], self._corpo())
            if len(partes) == 2 and metodo == "DELETE":
                return agenda_web.excluir(partes[1])
        if rota == "evento" and metodo == "POST":
            from zoneinfo import ZoneInfo
            from actions.google_agenda import google_agenda
            c = self._corpo()
            dia = _dt.date.fromisoformat(str(c.get("dia") or ""))
            fuso = ZoneInfo("America/Sao_Paulo")
            ini = _dt.datetime.combine(dia, _dt.time.fromisoformat(str(c.get("inicio"))), fuso)
            fim = _dt.datetime.combine(dia, _dt.time.fromisoformat(str(c.get("fim"))), fuso)
            r = str(google_agenda({"action": "create", "title": str(c.get("titulo") or "").strip(),
                                   "start": ini.isoformat(), "end": fim.isoformat(),
                                   "description": str(c.get("descricao") or "")[:2000],
                                   "timezone": "America/Sao_Paulo"}))
            if not r.startswith("status=done"):
                motivo = re.search(r"(?:reason|question)=(\"[^\"]*\"|\S+)", r)
                raise ValueError((motivo.group(1).strip('"') if motivo else r)[:300])
            return {"ok": True}
        return _NAO_ACHOU

    def _ecommerce(self, metodo, partes, q=None):
        """Lojas Shopify/Tray dos clientes: análise, propostas e aplicação com o seu OK."""
        from haizen import ecommerce as ec
        rota = partes[0] if partes else ""
        if rota == "" and metodo == "GET":
            return ec.painel()
        if rota == "config" and metodo == "POST":
            ec.salvar_config(self._corpo())
            return ec.painel()
        if rota == "lojas" and len(partes) == 1 and metodo == "POST":
            return ec.conectar_loja(self._corpo())
        if rota == "lojas" and len(partes) >= 2:
            lid = partes[1]
            acao = partes[2] if len(partes) > 2 else ""
            if acao == "" and metodo == "DELETE":
                ec.remover_loja(lid)
                return {"ok": True}
            if acao == "" and metodo == "POST":
                return ec.editar_loja(lid, self._corpo())
            if acao == "analisar" and metodo == "POST":
                return {"ok": ec.analisar_em_segundo_plano(lid)}
            if acao == "produtos" and metodo == "GET":
                return ec.buscar_produtos(lid, str((q or {}).get("busca") or ""))
            if acao == "propor" and metodo == "POST":
                c = self._corpo()
                return ec.propor(lid, str(c.get("tipo") or ""), str(c.get("titulo") or ""), str(c.get("motivo") or ""),
                                 c.get("detalhes") or {}, "manual")
        if rota == "analisar" and metodo == "POST":
            return {"ok": ec.analisar_em_segundo_plano(None)}
        if rota == "acoes" and len(partes) == 3 and metodo == "POST":
            aid, acao = int(partes[1]), partes[2]
            if acao == "aprovar":
                c = self._corpo()
                return ec.aprovar(aid, c.get("detalhes") if isinstance(c.get("detalhes"), dict) else None)
            if acao == "rejeitar":
                return ec.rejeitar(aid, str(self._corpo().get("nota") or ""))
        return _NAO_ACHOU

    # ── E-mail (Gmail) ──────────────────────────────────────────────────────
    def _correio(self, metodo, partes, q):
        from haizen import correio
        rota, sub = (partes + ["", ""])[:2]
        if metodo == "GET":
            if rota == "estado":
                return correio.situacao(self._url_retorno("/oauth/gmail"))
            if rota == "lista":
                return correio.listar(q.get("pasta") or "entrada", q.get("busca", ""), q.get("etiqueta", ""), q.get("pagina", ""), int(q.get("quantos") or 25))
            if rota == "nao_lidos":
                return {"n": correio.nao_lidos() if correio.conectado() else 0}
            if rota == "etiquetas":
                return correio.etiquetas()
            if rota == "conversa" and sub:
                return correio.ler_para_ia(sub) if q.get("enxuta") else correio.conversa(sub)
            if rota == "imagens" and sub:
                return {"tem": correio.tem_imagens_de_fora(sub)}
            if rota == "contatos":
                return correio.contatos(q.get("busca", ""))
            if rota == "rascunho" and sub:
                return correio.abrir_rascunho(sub)
            if rota == "preparar" and sub:
                return correio.preparar(sub, q.get("modo") or "responder")
        if metodo == "POST":
            c = self._corpo()
            if rota == "conectar":
                from haizen.central import acesso
                s = acesso.sessao(acesso.token_do_cookie(self.headers.get("Cookie"))) or {}
                return {"url": correio.url_autorizacao(self._url_retorno("/oauth/gmail"), s.get("email") or "")}
            if rota == "desconectar":
                correio.desconectar()
                return {"ok": True}
            if rota == "organizar":
                return correio.organizar(c.get("ids") or [], str(c.get("acao") or ""), str(c.get("etiqueta") or ""))
            if rota == "etiquetas":
                return correio.criar_etiqueta(c.get("nome"))
            if rota == "rascunho":
                return correio.salvar_rascunho(c)
            if rota == "enviar":
                return correio.enviar(c)
            if rota == "enviar_confirmando":
                return correio.enviar_confirmando(str(c.get("rascunho") or ""))
            if rota == "redigir":
                return correio.redigir(str(c.get("pedido") or ""), str(c.get("conversa") or ""), str(c.get("atual") or ""), str(c.get("para") or ""))
            if rota == "resumir" and sub:
                return correio.resumir(sub)
        if metodo == "DELETE" and rota == "rascunho" and sub:
            return correio.apagar_rascunho(sub)
        return _NAO_ACHOU

    def _correio_arquivo(self, url):
        from haizen import correio
        partes = [unquote(p) for p in url.path.split("/") if p][1:]
        q = parse_qs(url.query)
        try:
            if len(partes) == 3 and partes[0] == "anexo":
                dados, nome = correio.anexo(partes[1], partes[2])
                return self._binario(dados, "application/octet-stream", nome)
            if len(partes) != 2 or partes[0] != "corpo":
                return self._erro(HTTPStatus.NOT_FOUND, "não encontrado")
            fora = q.get("imagens") == ["1"]
            corpo = correio.pagina(partes[1], fora)
        except KeyError as e:
            return self._erro(HTTPStatus.NOT_FOUND, str(e).strip("'\""))
        except Exception as e:  # noqa: BLE001
            return self._erro(HTTPStatus.BAD_GATEWAY, str(e))
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        # nada do e-mail executa nem fala com fora; imagens da internet, só quando você pede
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'none'; frame-ancestors 'self'; base-uri 'none'; "
                         "sandbox allow-same-origin allow-popups allow-popups-to-escape-sandbox; img-src data:" + (" https: http:" if fora else ""))
        self.end_headers()
        self.wfile.write(corpo)

    def _retorno_gmail(self, url):
        from haizen import correio
        q = {k: v[-1] for k, v in parse_qs(url.query).items()}
        try:
            if q.get("error"):
                raise ValueError("você cancelou a conexão" if q["error"] == "access_denied" else f"o Google não autorizou ({q['error']})")
            email = correio.concluir(q.get("state", ""), q.get("code", ""))
            titulo, texto = "Gmail conectado", f"A conta {email} já está na tela E-mail do Atlas."
        except Exception as e:  # noqa: BLE001
            titulo, texto = "Não conectou", str(e)
        import html as _html
        corpo = (f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'><title>{_html.escape(titulo)}</title>"
                 f"<body style='font:18px system-ui;max-width:560px;margin:80px auto;padding:0 20px'><h1>{_html.escape(titulo)}</h1><p>{_html.escape(texto)}</p>"
                 f"<p><a href='/#/email'>Abrir a tela E-mail</a></p></body>").encode("utf-8")
        self._binario(corpo, "text/html; charset=utf-8")

    def _retorno_google_ads(self, url):
        """O Google volta aqui depois de você autorizar (página normal, não /api)."""
        from haizen.googleads import api as gapi
        q = {k: v[-1] for k, v in parse_qs(url.query).items()}
        try:
            if q.get("error"):
                raise ValueError(f"o Google não autorizou ({q['error']})")
            gapi.concluir(q.get("state", ""), q.get("code", ""))
            from haizen import googleads
            googleads.sincronizar_contas()
            titulo, texto = "Google Ads conectado", "Pode fechar esta aba e voltar ao Atlas: as contas já aparecem na tela Google Ads."
        except Exception as e:  # noqa: BLE001
            titulo, texto = "Não conectou", str(e)
        import html as _html
        corpo = (f"<!doctype html><meta charset=utf-8><title>{_html.escape(titulo)}</title>"
                 f"<body style='font:18px system-ui;max-width:560px;margin:80px auto;padding:0 20px'>"
                 f"<h1>{_html.escape(titulo)}</h1><p>{_html.escape(texto)}</p>"
                 f"<p><a href='/#/googleads'>Voltar para a tela Google Ads</a></p></body>").encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def _arquivo_canva(self, url):
        import mimetypes
        from haizen import canva
        pedacos = url.path.split("/")
        f = canva.arquivo_do_link(pedacos[3] if len(pedacos) > 3 else "")
        if not f:
            return self._erro(HTTPStatus.NOT_FOUND, "link vencido")
        dados = f.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", mimetypes.guess_type(f.name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(dados)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(dados)

    def _retorno_canva(self, url):
        """O Canva volta aqui depois de você autorizar."""
        from haizen import canva
        q = {k: v[-1] for k, v in parse_qs(url.query).items()}
        try:
            if q.get("error"):
                raise ValueError(f"o Canva não autorizou ({q.get('error_description') or q['error']})")
            canva.concluir(q.get("state", ""), q.get("code", ""))
            titulo, texto = "Canva conectado", "Os agentes de criação já podem usar o seu Canva. Pode voltar para o Atlas."
        except Exception as e:  # noqa: BLE001
            titulo, texto = "Não conectou", str(e)
        import html as _html
        self._pagina((f"<!doctype html><meta charset=utf-8><title>{_html.escape(titulo)}</title>"
                      f"<body style='font:18px system-ui;max-width:560px;margin:80px auto;padding:0 20px'>"
                      f"<h1>{_html.escape(titulo)}</h1><p>{_html.escape(texto)}</p>"
                      f"<p><a href='/#/skills'>Voltar para o Atlas</a></p></body>").encode("utf-8"))

    def _repertorio(self, metodo, partes, q):
        """Referências do dono (busca, link, print) e a receita das peças já entregues."""
        from haizen import repertorio as rep
        if not partes and metodo == "GET":
            cid = int(q["cliente"]) if str(q.get("cliente") or "").isdigit() else None
            return {"itens": rep.listar(cid), "historico": rep.historico(cid), "tipos": rep.TIPOS, "busca": rep.situacao_busca()}
        if partes == ["busca"]:
            if metodo == "POST":
                c = self._corpo()
                return rep.buscar(str(c.get("tema") or ""), bool(c.get("video")))
            return rep.situacao_busca()
        if len(partes) == 3 and partes[0] == "busca" and metodo == "GET":
            return _Arquivo(rep.arquivo_da_busca(partes[1], int(partes[2])).read_bytes(), "image/jpeg")
        if metodo == "POST" and partes in (["guardar"], ["link"], ["arquivos"]):
            c = self._corpo()
            comum = {"cliente_id": c.get("cliente_id") or None, "tipo": str(c.get("tipo") or "post"), "nota": str(c.get("nota") or "")}
            if partes == ["guardar"]:
                return rep.guardar_da_busca(str(c.get("busca") or ""), c.get("itens") or [], **comum)
            if partes == ["link"]:
                return rep.adicionar_link(str(c.get("link") or ""), **comum)
            return rep.adicionar_arquivos(c.get("anexos") or [], **comum)
        if partes and partes[0].isdigit():
            if len(partes) == 2 and metodo == "GET":
                return _Arquivo(rep.arquivo(int(partes[0]), int(partes[1])).read_bytes(), "image/jpeg")
            if metodo == "POST":
                return rep.editar(int(partes[0]), self._corpo())
            if metodo == "DELETE":
                rep.apagar(int(partes[0]))
                return {"ok": True}
        raise KeyError("rota do repertório não encontrada")

    def _canva(self, metodo, partes):
        from haizen import canva
        rota = partes[0] if partes else ""
        if rota == "" and metodo == "GET":
            return {**canva.situacao(), "retorno": self._url_retorno("/canva/retorno")}
        if rota == "app" and metodo == "POST":
            c = self._corpo()
            return canva.salvar_app(str(c.get("client_id") or ""), str(c.get("client_secret") or ""),
                                    str(c.get("mcp_url") or ""))
        if rota == "conectar" and metodo == "POST":
            return {"url": canva.url_autorizacao(self._url_retorno("/canva/retorno"))}
        if rota == "desconectar" and metodo == "POST":
            return canva.desconectar()
        if rota == "testar" and metodo == "POST":
            return {"ferramentas": [t["nome"] for t in canva.ferramentas()]}
        raise KeyError("rota do Canva não encontrada")

    def _url_retorno(self, caminho: str) -> str:
        from haizen.central import acesso
        if acesso.ativo():
            return f"{acesso.url_publica()}{caminho}"
        return f"http://{self.headers.get('Host', f'127.0.0.1:{PORTA}')}{caminho}"

    def _retorno_tiktok(self, url):
        """O TikTok volta aqui depois de você autorizar."""
        from haizen.social import tiktok
        q = {k: v[-1] for k, v in parse_qs(url.query).items()}
        try:
            if q.get("error"):
                raise ValueError(f"o TikTok não autorizou ({q.get('error_description') or q['error']})")
            s = tiktok.concluir(q.get("state", ""), q.get("code", ""))
            titulo, texto = "TikTok conectado", f"Conta {s.get('usuario') or ''} ligada ao Atlas. Pode voltar para a tela Social."
        except Exception as e:  # noqa: BLE001
            titulo, texto = "Não conectou", str(e)
        import html as _html
        self._pagina((f"<!doctype html><meta charset=utf-8><title>{_html.escape(titulo)}</title>"
                      f"<body style='font:18px system-ui;max-width:560px;margin:80px auto;padding:0 20px'>"
                      f"<h1>{_html.escape(titulo)}</h1><p>{_html.escape(texto)}</p>"
                      f"<p><a href='/#/social'>Voltar para a tela Social</a></p></body>").encode("utf-8"))

    def _googleads(self, metodo, partes, q=None):
        from haizen import googleads as ga
        from haizen.googleads import api as gapi
        rota = partes[0] if partes else ""
        if rota == "" and metodo == "GET":
            return ga.painel()
        if rota == "config" and metodo == "POST":
            ga.salvar_config(self._corpo())
            return ga.painel()
        if rota == "autorizar" and metodo == "POST":
            from haizen.central import acesso
            host = self.headers.get("Host", f"127.0.0.1:{PORTA}")
            if acesso.ativo():
                retorno = f"{acesso.url_publica()}/oauth/google-ads"
            elif host.split(":")[0] in ("127.0.0.1", "localhost"):
                retorno = f"http://127.0.0.1:{PORTA}/oauth/google-ads"
            else:
                raise ValueError("conecte o Google Ads pelo próprio computador (o Google só volta para 127.0.0.1)")
            return {"url": gapi.url_autorizacao(retorno,
                                                youtube=self._corpo().get("youtube", True) is not False)}
        if rota == "midia" and metodo == "GET":
            from haizen.googleads import midia
            ref = str((q or {}).get("ref") or "")
            p_ = midia.arquivo(ref)
            if p_.suffix.lower() in midia.VIDEOS:
                return midia.info_video(ref)
            return midia.conferir_imagem(ref)
        if rota == "desconectar" and metodo == "POST":
            gapi.desconectar()
            return ga.painel()
        if rota == "sincronizar" and metodo == "POST":
            ga.sincronizar_contas()
            return ga.painel()
        if rota == "analisar" and metodo == "POST":
            return {"ok": ga.analisar_em_segundo_plano(None)}
        if rota == "contas" and len(partes) >= 2:
            cid, acao = partes[1], (partes[2] if len(partes) > 2 else "")
            if acao == "" and metodo == "POST":
                return ga.editar_conta(cid, self._corpo())
            if acao == "indicadores" and len(partes) == 4 and partes[3] == "exportar" and metodo == "GET":
                return _exportar_indicadores("google", ga.conta(cid), q or {})
            if acao == "indicadores" and metodo == "GET":
                from haizen import indicadores
                q = q or {}
                if q.get("novo"):
                    indicadores.limpar_cache()
                c = ga.conta(cid)
                an = ga.ultima_analise(c["id"])
                return {**indicadores.google(c["id"], q.get("ini", ""), q.get("fim", "")), "conta_info": c,
                        "analise": {k: an.get(k) for k in ("criado_em", "resumo", "saude", "alertas")} if an else None,
                        "acoes": ga.acoes(c["id"], ("proposta", "erro"))}
            if acao == "publicos" and metodo == "GET":
                return ga.publicos(cid, str((q or {}).get("campanha") or ""), str((q or {}).get("buscar") or ""))
            if acao == "anuncios" and metodo == "GET":
                return ga.anuncios(cid, str((q or {}).get("campanha") or ""))
            if acao == "analisar" and metodo == "POST":
                return {"ok": ga.analisar_em_segundo_plano(cid)}
            if acao == "propor" and metodo == "POST":
                c = self._corpo()
                return ga.propor(cid, str(c.get("tipo") or ""), str(c.get("titulo") or ""), str(c.get("motivo") or ""),
                                 c.get("detalhes") or {}, "manual")
        if rota == "acoes" and len(partes) == 3 and metodo == "POST":
            aid, acao = int(partes[1]), partes[2]
            if acao == "aprovar":
                c = self._corpo()
                return ga.aprovar(aid, c.get("detalhes") if isinstance(c.get("detalhes"), dict) else None,
                                  c.get("ativar") if isinstance(c.get("ativar"), bool) else None)
            if acao == "rejeitar":
                return ga.rejeitar(aid, str(self._corpo().get("nota") or ""))
            if acao == "editar":
                return ga.editar(aid, self._corpo().get("detalhes") or {})
        return _NAO_ACHOU

    def _rotina(self, metodo, partes, q=None):
        """Resumo da manhã, backup, cobranças e relatórios mensais."""
        from haizen import rotina
        rota = partes[0] if partes else ""
        if rota == "" and metodo == "GET":
            return rotina.painel()
        if rota == "config" and metodo == "POST":
            return rotina.salvar_config(self._corpo())
        if rota == "resumo" and metodo == "GET":
            return rotina.resumo()
        if rota == "resumo" and partes[1:] == ["enviar"] and metodo == "POST":
            return rotina.enviar_resumo()
        if rota == "backup" and metodo == "POST":
            return {"arquivo": str(rotina.fazer_backup())}
        if rota == "cobrancas" and len(partes) == 1 and metodo == "POST":
            return {"novas": rotina.gerar_cobrancas()}
        if rota == "cobrancas" and len(partes) == 3 and metodo == "POST":
            bid, acao = int(partes[1]), partes[2]
            if acao == "enviar":
                c = self._corpo()
                return rotina.enviar_cobranca(bid, c.get("texto"), c.get("contato"))
            if acao == "descartar":
                return rotina.descartar_cobranca(bid)
        if rota == "relatorios" and len(partes) == 1 and metodo == "POST":
            c = self._corpo()
            conta, mes = str(c.get("conta_id") or ""), str(c.get("mes") or "")
            import threading as _th
            if conta and mes:
                _th.Thread(target=rotina.gerar_relatorio, args=(conta, mes), daemon=True).start()
            else:
                _th.Thread(target=rotina.gerar_relatorios_do_mes, daemon=True).start()
            return {"ok": True}
        if rota == "relatorios" and len(partes) >= 2:
            rid = int(partes[1])
            acao = partes[2] if len(partes) > 2 else ""
            if acao == "aprovar" and metodo == "POST":
                return rotina.aprovar_relatorio(rid)
            if acao == "enviar" and metodo == "POST":
                c = self._corpo()
                return rotina.enviar_relatorio(rid, str(c.get("texto") or ""), str(c.get("contato") or ""))
            if acao == "pdf" and metodo == "GET":
                r = rotina.relatorio(rid)
                if not Path(r["arquivo"]).is_file():
                    raise KeyError("PDF não encontrado")
                return _Arquivo(Path(r["arquivo"]).read_bytes(), "application/pdf")
        return _NAO_ACHOU

    def _social(self, metodo, partes, q=None):
        """O Instagram da HAIZEN: análise, raio-x, calendário, produção e publicação."""
        from haizen import social
        rota = partes[0] if partes else ""
        if rota == "" and metodo == "GET":
            return social.painel()
        if rota in ("comentarios", "engajamento", "mural", "tiktok"):
            return self._social_operando(metodo, partes, q)
        if rota == "conectar" and metodo == "POST":
            c = self._corpo()
            return social.conectar(str(c.get("token") or ""))
        if rota == "config" and metodo == "POST":
            return social.salvar_config(self._corpo())
        if rota == "analisar" and metodo == "POST":
            social.em_segundo_plano(social.analisar, "analisando o perfil")
            return {"ok": True}
        if rota == "raiox" and metodo == "POST":
            alvo = str(self._corpo().get("alvo") or "")
            if not alvo.strip():
                raise ValueError("cole o @ do perfil e, se quiser, o link do post")
            social.em_segundo_plano(lambda: social.raio_x(alvo), "fazendo o raio-x")
            return {"ok": True}
        if rota == "raiox" and len(partes) == 4 and partes[2] == "adaptar" and metodo == "POST":
            return social.adaptar(int(partes[1]), int(partes[3]))
        if rota == "analises" and len(partes) == 2 and metodo == "GET":
            return social.analise(int(partes[1]))
        if rota == "itens" and len(partes) == 1 and metodo == "POST":
            return social.criar_item(self._corpo(), "manual")
        if rota == "itens" and len(partes) >= 2:
            iid = int(partes[1])
            acao = partes[2] if len(partes) > 2 else ""
            if not acao and metodo == "PATCH":
                return social.editar_item(iid, self._corpo())
            if acao == "aprovar" and metodo == "POST":
                return social.aprovar_item(iid)
            if acao == "desagendar" and metodo == "POST":
                return social.desagendar(iid)
            if acao == "descartar" and metodo == "POST":
                return social.descartar(iid)
            if acao == "publicar" and metodo == "POST":
                return social.publicar_item(iid, str(self._corpo().get("quando") or ""))
            if acao == "tiktok" and metodo == "POST":
                from haizen.social import tiktok
                videos = [Path(a) for a in social.item_(iid)["arquivos"] if a.lower().endswith((".mp4", ".mov"))]
                if not videos:
                    raise ValueError("este item não tem vídeo: o TikTok só recebe vídeo")
                return tiktok.enviar_rascunho(videos[0], social.item_(iid)["tema"])
            if acao == "arquivo" and metodo == "GET":
                from haizen.central import anexos
                arqs = social.item_(iid)["arquivos"]
                i = int((q or {}).get("i") or 0)
                if not 0 <= i < len(arqs) or not Path(arqs[i]).is_file():
                    raise KeyError("arquivo não encontrado")
                return _Arquivo(Path(arqs[i]).read_bytes(), anexos.tipo(Path(arqs[i])))
        return _NAO_ACHOU

    def _social_operando(self, metodo, partes, q=None):
        """Comentários, engajamento do dia, mural de referências e TikTok."""
        from haizen.central import acesso
        from haizen.social import engajamento as eng, tiktok
        rota, resto = partes[0], partes[1:]
        if rota == "comentarios" and metodo == "POST":
            if resto == ["sincronizar"]:
                n = eng.sincronizar_comentarios()
                return {"novos": n}
            if resto == ["sugerir"]:
                eng.em_segundo_plano(eng.sugerir_respostas, "escrevendo respostas")
                return {"ok": True}
            if len(resto) == 2 and resto[1] == "executar":
                c = self._corpo()
                return eng.executar(resto[0], c.get("texto"), c.get("acao"))
            if len(resto) == 2 and resto[1] == "ignorar":
                return eng.ignorar(resto[0])
        if rota == "engajamento" and metodo == "POST":
            if resto == ["config"]:
                return eng.salvar_config(self._corpo())
            if resto == ["montar"]:
                eng.em_segundo_plano(eng.montar_lista, "montando o engajamento do dia")
                return {"ok": True}
            if len(resto) == 2:
                return eng.acao_engajamento(int(resto[0]), resto[1])
        if rota == "mural" and metodo == "POST":
            if resto == ["montar"]:
                eng.em_segundo_plano(eng.montar_mural, "montando o mural de referências")
                return {"ok": True}
            if len(resto) == 2 and resto[0] == "ideias":
                return eng.ideia_para_calendario(int(resto[1]))
        if rota == "tiktok":
            if resto == ["app"] and metodo == "POST":
                c = self._corpo()
                return tiktok.salvar_app(str(c.get("client_key") or ""), str(c.get("client_secret") or ""), c.get("contato"))
            if resto == ["conectar"] and metodo == "POST":
                if acesso.url_publica():
                    retorno = f"{acesso.url_publica()}/tiktok/retorno"
                else:
                    raise ValueError("o TikTok precisa do endereço público do Atlas (HAIZEN_URL_PUBLICA) para voltar depois da autorização")
                return {"url": tiktok.url_autorizacao(retorno)}
            if resto == ["desconectar"] and metodo == "POST":
                tiktok.desconectar()
                return tiktok.situacao()
            if len(resto) == 2 and resto[0] == "status" and metodo == "POST":
                return tiktok.status(resto[1])
        return _NAO_ACHOU

    def _trafego(self, metodo, partes, q=None):
        """O gestor de tráfego: análise diária do Meta Ads e otimizações com aprovação."""
        from haizen import trafego
        rota = partes[0] if partes else ""
        if rota == "" and metodo == "GET":
            return trafego.painel()
        if rota == "conectar" and metodo == "POST":
            trafego.em_segundo_plano(trafego.descobrir, "conectando")
            return {"ok": True}
        if rota == "analisar" and metodo == "POST":
            contas = self._corpo().get("contas") or None
            trafego.em_segundo_plano(lambda: trafego.rodada(contas), "analisando")
            return {"ok": True}
        if rota == "config" and metodo == "POST":
            return trafego.salvar_config(self._corpo())
        if rota == "resumo" and metodo == "GET":
            return {"texto": trafego.resumo_texto()}
        if rota == "contas" and len(partes) == 3 and partes[2] == "indicadores" and metodo == "GET":
            from haizen import indicadores
            q = q or {}
            if q.get("novo"):
                indicadores.limpar_cache()
            c = trafego.conta(unquote(partes[1]))
            r = indicadores.meta(c["id"], q.get("ini", ""), q.get("fim", ""), c.get("objetivo") or "", c.get("resultado") or "")
            return {**r, "conta_info": c, "analise": trafego.ultimas_analises().get(c["id"]),
                    "acoes": [a for a in trafego.acoes(("proposta", "aplicando", "falhou")) if a["conta_id"] == c["id"]]}
        if rota == "contas" and len(partes) == 4 and partes[2:] == ["indicadores", "exportar"] and metodo == "GET":
            return _exportar_indicadores("meta", trafego.conta(unquote(partes[1])), q or {})
        if rota == "contas" and len(partes) == 2 and metodo == "PATCH":
            return trafego.atualizar_conta(unquote(partes[1]), self._corpo())
        if rota == "analises" and len(partes) == 2 and metodo == "GET":
            return trafego.analise(int(partes[1]))
        if rota == "trabalhos" and metodo == "GET":
            return trafego.trabalhos_com_pecas()
        if rota == "criativos" and metodo == "POST":
            c = self._corpo()
            conta_id = str(c.get("conta_id") or "")
            trafego.conta(conta_id)
            trafego.em_segundo_plano(lambda: trafego.preparar_criativos(
                conta_id, str(c.get("pedido") or ""), int(c.get("trabalho_id") or 0) or None, c.get("anexos") or []),
                "preparando os criativos")
            return {"ok": True}
        if rota == "acoes" and len(partes) == 3 and partes[2] == "arquivo" and metodo == "GET":
            from haizen.central import anexos
            arq = trafego.arquivo_da_acao(int(partes[1]), int(q.get("i") or 0))
            if arq.stat().st_size > 200_000_000:
                raise ValueError("arquivo grande demais para mostrar aqui")
            return _Arquivo(arq.read_bytes(), anexos.tipo(arq))
        if rota == "acoes" and len(partes) == 3 and metodo == "POST":
            aid = int(partes[1])
            if partes[2] == "aprovar":
                c = self._corpo()
                return trafego.aprovar(aid, ativar=bool(c.get("ativar")), nota=str(c.get("nota") or "")[:1500])
            if partes[2] == "rejeitar":
                return trafego.rejeitar(aid, str(self._corpo().get("motivo") or ""))
            if partes[2] == "editar" and metodo == "POST":
                return trafego.editar(aid, self._corpo())
        if rota == "acoes" and len(partes) == 1 and metodo == "POST":
            c = self._corpo()
            return trafego.propor(str(c.get("conta_id") or ""), str(c.get("tipo") or "manual"),
                                  str(c.get("alvo_nome") or ""), str(c.get("motivo") or ""),
                                  str(c.get("nivel") or ""), str(c.get("alvo_id") or ""), str(c.get("de") or ""),
                                  str(c.get("para") or ""), str(c.get("impacto") or ""),
                                  str(c.get("prioridade") or "media"), c.get("detalhes") or {})
        return _NAO_ACHOU

    def _pc(self, metodo, partes):
        """O Claude (cérebro do Atlas) controlando o PC pelas ações do Atlas.
        Ações irreversíveis caem na confirmação da tela, como na voz."""
        from haizen.central import cerebro
        rota = partes[0] if partes else ""
        if rota == "acoes" and metodo == "GET":
            return [{"nome": n, "descricao": t.get("description", ""), "parametros": t.get("parameters", {})}
                    for n, t in cerebro._acoes_pc().items()]
        if rota == "acao" and metodo == "POST":
            c = self._corpo()
            nome = str(c.get("nome") or "")
            if nome not in cerebro._MODULO:
                raise ValueError(f"ação desconhecida: {nome}")
            cerebro.ligar_confirmacoes()
            r = cerebro.executar_ferramenta(nome, dict(c.get("parametros") or {}))
            return {"resultado": str(r)[:6000], "confirmacao": cerebro.confirmacao_pendente()}
        return _NAO_ACHOU

    def _janela(self, metodo, partes, q):
        """A interface comandando o Atlas da janela (só quando ele está aberto)."""
        from haizen.central import janela
        p = janela.ponte()
        if p is None:
            return _NAO_ACHOU
        rota = partes[0] if partes else ""
        if rota == "estado" and metodo == "GET":
            from haizen.central import cerebro
            hist = cerebro.historico(1)
            return {**p.estado(int(q.get("desde") or 0)),
                    "ultima": hist[-1]["criado_em"] if hist else 0}
        if rota == "agente" and metodo == "POST":
            if not hasattr(p, "agente"):
                raise ValueError("reinicie o Atlas para usar este botão")
            p.agente(bool(self._corpo().get("ligado")))
            return {"ok": True}
        if rota == "mensagem" and metodo == "POST":
            texto = str(self._corpo().get("texto") or "").strip()
            if not texto:
                raise ValueError("mensagem vazia")
            p.enviar(texto[:4000])
            return {"ok": True}
        if rota == "microfone" and metodo == "POST":
            p.microfone(bool(self._corpo().get("ligado")))
            return {"ok": True}
        if rota == "acordar" and metodo == "POST":
            p.acordar()
            return {"ok": True}
        if rota == "interromper" and metodo == "POST":
            p.interromper()
            return {"ok": True}
        if rota == "ajuste" and metodo == "POST":
            nome = str(self._corpo().get("nome") or "")
            if nome not in janela.AJUSTES:
                raise ValueError("ajuste desconhecido")
            p.abrir(nome)
            return {"ok": True}
        return _NAO_ACHOU

    def _sistema(self, metodo, partes, q=None):
        rota = partes[0] if partes else ""
        if rota == "versao" and metodo == "GET":
            from haizen.central import acesso
            s = acesso.sessao(acesso.token_do_cookie(self.headers.get("Cookie"))) if acesso.ativo() else None
            return {"desatualizado": desatualizado(), "pode_reiniciar": bool(COMANDO_REINICIO),
                    "pid": os.getpid(), "servidor": acesso.ativo(), "email": (s or {}).get("email", "")}
        if rota == "reiniciar" and metodo == "POST":
            reiniciar()
            return {"ok": True}
        if rota == "atualizacao" and metodo == "GET":
            from haizen.central import atualizar
            return atualizar.info(buscar=(q or {}).get("buscar") != "0")
        if rota == "atualizar" and metodo == "POST":
            from haizen.central import atualizar
            return atualizar.iniciar(self._corpo().get("acao") or "atualizar")
        if rota == "diagnostico" and metodo == "GET":
            from haizen.central import atualizar
            import time as _t
            return _Arquivo(atualizar.diagnostico(), "application/zip",
                            f"jarvis-diagnostico-{_t.strftime('%Y-%m-%d-%H%M')}.zip")
        if rota == "desligar" and metodo == "POST":
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
            if host not in _HOSTS:
                raise ValueError("só pelo próprio PC")
            threading.Thread(target=desligar, daemon=True).start()
            return {"ok": True}
        if rota == "sair" and metodo == "POST":
            # Só de dentro do PC: é assim que uma cópia nova pede a vez.
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
            if host not in _HOSTS:
                raise ValueError("só pelo próprio PC")
            threading.Thread(target=lambda: (parar(), os._exit(0)), daemon=True).start()
            return {"ok": True}
        return _NAO_ACHOU

    def _jarvis(self, metodo, partes, q):
        from haizen.central import cerebro
        rota = partes[0] if partes else ""
        if rota == "estado" and metodo == "GET":
            return {**cerebro.estado(), "confirmacao": cerebro.confirmacao_pendente()}
        if rota == "buscar" and metodo == "GET":
            return cerebro.buscar_mensagens(q.get("texto", ""), int(q.get("limite") or 6), int(q.get("dias") or 30))
        if rota == "historico" and metodo == "GET":
            return cerebro.historico(int(q.get("limite") or 40))
        if rota == "historico" and metodo == "DELETE":
            cerebro.limpar_historico()
            return {"ok": True}
        if rota == "mensagem" and metodo == "POST":
            c = self._corpo()
            return cerebro.responder(c.get("texto", ""), bool(c.get("voz")), c.get("anexos") or [])
        if rota == "ouvir" and metodo == "POST":
            return {"texto": cerebro.ouvir(self._bruto(), int(q.get("taxa") or 16000))}
        if rota == "falar" and metodo == "POST":
            return _Audio(cerebro.falar(self._corpo().get("texto", "")))
        if rota == "confirmacao" and metodo == "GET":
            return {"confirmacao": cerebro.confirmacao_pendente()}
        if rota == "confirmacao" and metodo == "POST":
            cerebro.resolver_confirmacao(bool(self._corpo().get("aceitar")))
            return {"ok": True}
        return _NAO_ACHOU

    def _estatico(self, caminho: str):
        rel = "index.html" if caminho in ("/", "") else caminho.lstrip("/")
        if not re.fullmatch(r"[A-Za-z0-9_\-./]+", rel) or ".." in rel:
            return self._erro(HTTPStatus.NOT_FOUND, "não encontrado")
        arq = (ESTATICOS / rel).resolve()
        if ESTATICOS.resolve() not in arq.parents or not arq.is_file():
            arq = ESTATICOS / "index.html"      # rotas da página única
        corpo = arq.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", _TIPOS.get(arq.suffix, "application/octet-stream"))
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                         "img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self' wss://generativelanguage.googleapis.com")
        if arq.name == "sw.js":
            self.send_header("Service-Worker-Allowed", "/")
        self.end_headers()
        self.wfile.write(corpo)


_NAO_ACHOU = object()


class _Audio:
    def __init__(self, dados: bytes):
        self.dados = dados


def _exportar_indicadores(plataforma: str, conta: dict, q: dict) -> "_Arquivo":
    from haizen import exportar, indicadores
    i, f, _, _ = indicadores.periodo(q.get("ini", ""), q.get("fim", ""))
    formato = (q.get("formato") or "pdf").lower().replace("jpeg", "jpg")
    dados = exportar.indicadores(plataforma, conta["id"], i.isoformat(), f.isoformat(), formato, PORTA)
    nome = exportar.nome_arquivo(conta.get("cliente_nome") or conta.get("nome") or "", plataforma, i.isoformat(),
                                 f.isoformat(), formato)
    return _Arquivo(dados, exportar.TIPOS[formato], nome)


class _Arquivo:
    """Um arquivo produzido por um agente, para a página mostrar."""
    def __init__(self, dados: bytes, tipo: str, nome: str = ""):
        self.dados, self.tipo, self.nome = dados, tipo, nome


_TIPOS_ENTREGA = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
                  ".gif": "image/gif", ".svg": "image/svg+xml", ".mp4": "video/mp4", ".webm": "video/webm",
                  ".mov": "video/quicktime", ".pdf": "application/pdf", ".md": "text/plain; charset=utf-8",
                  ".txt": "text/plain; charset=utf-8", ".csv": "text/plain; charset=utf-8",
                  ".html": "text/plain; charset=utf-8", ".mp3": "audio/mpeg"}
_servidor: ThreadingHTTPServer | None = None
_lock = threading.Lock()


def url() -> str:
    return f"http://127.0.0.1:{PORTA}/"


def _pedir_para_sair() -> bool:
    """Pede à cópia que está na porta para fechar. True se ela aceitou."""
    import http.client
    try:
        from haizen.central import acesso
        c = http.client.HTTPConnection("127.0.0.1", PORTA, timeout=3)
        c.request("POST", "/api/sistema/sair", body=b"{}",
                  headers={"X-Central": "1", "Host": f"127.0.0.1:{PORTA}",
                           "Content-Type": "application/json", **acesso.cabecalho_interno()})
        return c.getresponse().status == 200
    except OSError:
        return False


def iniciar(abrir_navegador: bool = True, assumir: bool = False, espera: float = 20) -> str:
    """Sobe o servidor em segundo plano (uma vez) e devolve o endereço.

    assumir=True (jarvis_web.py): se uma cópia antiga ocupa a porta, pede para
    ela fechar e assume o lugar, para o navegador nunca falar com código velho.
    """
    import time
    global _servidor
    with _lock:
        pediu = False
        limite = time.monotonic() + (espera if assumir else 0)
        while _servidor is None:
            try:
                _servidor = ThreadingHTTPServer(("127.0.0.1", PORTA), _Handler)
            except OSError:
                if not assumir or time.monotonic() > limite:
                    if assumir:
                        raise RuntimeError(
                            f"A porta {PORTA} continua ocupada por outro programa. Feche os "
                            "processos python.exe/pythonw.exe no Gerenciador de Tarefas e tente de novo.")
                    break        # janela antiga: usa a central que já está aberta
                if not pediu:
                    pediu = _pedir_para_sair()
                time.sleep(0.5)
            else:
                threading.Thread(target=_servidor.serve_forever, name="central-haizen",
                                 daemon=True).start()
                _retomar_fila()
                try:
                    from haizen import trafego
                    trafego.iniciar_agenda()          # análise diária do Meta Ads
                    from haizen import social
                    social.iniciar_agenda()           # Instagram: análise semanal, publicações agendadas
                    from haizen import rotina
                    rotina.iniciar_agenda()           # resumo da manhã, backup, cobranças, relatório mensal
                    try:                              # entregas avisadas no WhatsApp ainda esperando resposta
                        from haizen import aprovacao_whatsapp
                        aprovacao_whatsapp.vigiar()
                    except Exception as e:  # noqa: BLE001
                        print(f"[HAIZEN] aprovação no WhatsApp: {e}")
                    from haizen import ecommerce
                    ecommerce.iniciar_agenda()        # lojas Shopify/Tray: análise diária, fim das promoções
                    from haizen import googleads
                    googleads.iniciar_agenda()        # Google Ads dos clientes: análise diária
                except Exception as e:  # noqa: BLE001
                    print(f"[Tráfego] agenda não iniciou: {e}")
    if abrir_navegador:
        webbrowser.open(url())
    return url()


def desligar(espera: float = 0.4) -> None:
    """Desliga o Atlas inteiro: WhatsApp escondido, central, janela e voz.
    O que estava sendo feito pelos agentes volta à fila na próxima vez."""
    import time as _time
    _time.sleep(espera)                 # a resposta chega à página (ou é falada) antes
    try:
        from core import whatsapp_web
        whatsapp_web.fechar()
    except Exception:  # noqa: BLE001
        pass
    from haizen.central import janela
    ponte = janela.ponte()
    if ponte is not None and hasattr(ponte, "desligar"):
        try:
            ponte.desligar()            # a janela fecha e encerra o processo
            _time.sleep(5)
        except Exception:  # noqa: BLE001
            pass
    parar()
    os._exit(0)


def _retomar_fila() -> None:
    """Trabalhos que ficaram pela metade quando o Atlas fechou voltam à fila,
    e a fila volta a andar: o escritório não fica parado esperando um comando."""
    try:
        # Trabalhos parados pelo limite do Claude: voltam agora se ele já liberou.
        from haizen import uso
        lim = uso.config().get("limite") or {}
        import time as _t
        if lim.get("volta_em", 0) > _t.time():
            worker.agendar_retomada(lim["volta_em"])
            worker._vigiar_limite(10)                 # o limite pode ter liberado enquanto o Atlas estava fechado
        else:
            worker.retomar_apos_limite()
        if store.recuperar_interrompidos() or store.listar_trabalhos("na_fila", 1):
            worker.iniciar()
    except Exception as e:  # noqa: BLE001
        print(f"[HAIZEN] não consegui retomar a fila: {e}")
    worker.vigiar_fila()


def parar() -> None:
    global _servidor
    with _lock:
        if _servidor is not None:
            _servidor.shutdown()
            _servidor.server_close()
            _servidor = None

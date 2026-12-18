"""Canva da HAIZEN pelo servidor MCP oficial do Canva (Canva for AI assistants).

- Conectar: você cria um app no Developer Portal do Canva (canva.com/developers), liga o "Canva MCP",
  cadastra o endereço de retorno do Atlas e cola aqui o Client ID e o Client secret (ficam
  criptografados). Depois autoriza com a sua conta Canva (Pro). O token também fica criptografado.
- Usar: os agentes de criação chamam as ferramentas do Canva (gerar design, editar, subir imagem,
  exportar PNG/MP4/PDF). Tudo acontece na SUA conta: os designs aparecem no seu Canva para ajustar.
- Para subir uma foto da pasta do cliente no Canva, o Atlas cria um link público temporário (30 min)
  que só abre aquele arquivo.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

MCP_PADRAO = "https://api.canva.com/connect/v1/mcp"     # apps do Developer Portal (Client ID + secret)
AUTORIZAR_PADRAO = "https://www.canva.com/api/oauth/authorize"
TOKEN_PADRAO = "https://api.canva.com/rest/v1/oauth/token"
ESCOPOS_PADRAO = ("design:content:read design:content:write design:meta:read asset:read asset:write folder:read "
                  "folder:write brandtemplate:meta:read brandtemplate:content:read profile:read comment:read "
                  "comment:write")
PROTOCOLO = "2025-06-18"
VALIDADE_LINK = 1800
_PENDENTE: dict = {}                 # state -> {"redirect", "verificador", "criado"}
_TRAVA = threading.Lock()
_SESSAO: dict = {}                   # sessão MCP reaproveitada neste processo


class ErroCanva(ValueError):
    pass


# ── configuração (criptografada) ───────────────────────────────────────────
def _arq() -> Path:
    from core.data_paths import data_dir
    return Path(data_dir()) / "canva.json"


def _ler() -> dict:
    try:
        return json.loads(_arq().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _gravar(d: dict) -> None:
    f = _arq()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, f)


def _abrir(v: str) -> str:
    from haizen import segredo
    try:
        return segredo.abrir(v) if v else ""
    except Exception:  # noqa: BLE001
        return ""


def _fechar(v: str) -> str:
    from haizen import segredo
    return segredo.fechar(v) if v else ""


def url_mcp() -> str:
    return (os.environ.get("CANVA_MCP_URL") or _ler().get("mcp_url") or MCP_PADRAO).strip()


def salvar_app(client_id: str, client_secret: str, mcp_url: str = "") -> dict:
    d = _ler()
    if client_id.strip():
        d["client_id"] = _fechar(client_id.strip())
    if client_secret.strip():
        d["client_secret"] = _fechar(client_secret.strip())
    if mcp_url.strip():
        d["mcp_url"] = mcp_url.strip()
    _gravar(d)
    return situacao()


def situacao() -> dict:
    d = _ler()
    return {"app": bool(d.get("client_id") and d.get("client_secret")), "conectado": bool(d.get("refresh_token")),
            "usuario": d.get("usuario") or "", "desde": d.get("desde", 0), "erro": d.get("erro") or "",
            "mcp": url_mcp()}


def desconectar() -> dict:
    d = _ler()
    for k in ("access_token", "refresh_token", "vence", "usuario", "desde", "erro"):
        d.pop(k, None)
    _gravar(d)
    _SESSAO.clear()
    return situacao()


# ── OAuth (código + PKCE) ──────────────────────────────────────────────────
def _http(metodo: str, url: str, corpo: bytes | None = None, cab: dict | None = None, timeout: int = 90):
    req = urllib.request.Request(url, data=corpo, method=metodo, headers={"User-Agent": "HAIZEN-Atlas/1.0", **(cab or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers or {}), e.read() or b""
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise ErroCanva(f"sem conexão com o Canva ({type(e).__name__}: {e})") from None


def _metadados() -> dict:
    """Endpoints de OAuth anunciados pelo servidor MCP (RFC 9728/8414), com os do Canva como reserva."""
    d = _ler()
    if d.get("meta") and time.time() - d["meta"].get("lido", 0) < 7 * 86400:
        return d["meta"]
    meta = {"authorization_endpoint": AUTORIZAR_PADRAO, "token_endpoint": TOKEN_PADRAO, "scopes": ESCOPOS_PADRAO}
    u = urllib.parse.urlsplit(url_mcp())
    origem = f"{u.scheme}://{u.netloc}"
    try:
        servidores, escopos = [], []
        for caminho in (f"/.well-known/oauth-protected-resource{u.path}", "/.well-known/oauth-protected-resource"):
            cod, _, corpo = _http("GET", origem + caminho, timeout=20)
            if cod == 200:
                j = json.loads(corpo)
                servidores, escopos = j.get("authorization_servers") or [], j.get("scopes_supported") or []
                break
        for s in servidores[:1]:
            su = urllib.parse.urlsplit(s.rstrip("/"))
            for caminho in (f"/.well-known/oauth-authorization-server{su.path}", "/.well-known/oauth-authorization-server",
                            f"/.well-known/openid-configuration{su.path}"):
                cod, _, corpo = _http("GET", f"{su.scheme}://{su.netloc}{caminho}", timeout=20)
                if cod == 200:
                    j = json.loads(corpo)
                    meta["authorization_endpoint"] = j.get("authorization_endpoint") or meta["authorization_endpoint"]
                    meta["token_endpoint"] = j.get("token_endpoint") or meta["token_endpoint"]
                    escopos = escopos or j.get("scopes_supported") or []
                    break
        if escopos:
            meta["scopes"] = " ".join(escopos)
    except (ErroCanva, ValueError):
        pass
    meta["scopes"] = os.environ.get("CANVA_ESCOPOS", "").strip() or meta["scopes"]
    meta["lido"] = time.time()
    d["meta"] = meta
    _gravar(d)
    return meta


def url_autorizacao(redirect: str) -> str:
    d = _ler()
    cid = _abrir(d.get("client_id", ""))
    if not cid or not _abrir(d.get("client_secret", "")):
        raise ValueError("cole o Client ID e o Client secret do app do Canva antes de conectar")
    meta = _metadados()
    verificador = secrets.token_urlsafe(64)[:96]
    desafio = base64.urlsafe_b64encode(hashlib.sha256(verificador.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(24)
    _PENDENTE[state] = {"redirect": redirect, "verificador": verificador, "criado": time.time()}
    for k in [k for k, v in _PENDENTE.items() if time.time() - v["criado"] > 900]:
        _PENDENTE.pop(k, None)
    return meta["authorization_endpoint"] + "?" + urllib.parse.urlencode({
        "response_type": "code", "client_id": cid, "redirect_uri": redirect, "scope": meta["scopes"],
        "state": state, "code_challenge": desafio, "code_challenge_method": "S256", "resource": url_mcp()})


def _pedir_token(campos: dict) -> dict:
    d = _ler()
    cid, sec = _abrir(d.get("client_id", "")), _abrir(d.get("client_secret", ""))
    basico = base64.b64encode(f"{cid}:{sec}".encode()).decode()
    cod, _, corpo = _http("POST", _metadados()["token_endpoint"], urllib.parse.urlencode(campos).encode(),
                          {"Authorization": f"Basic {basico}", "Content-Type": "application/x-www-form-urlencoded"})
    try:
        j = json.loads(corpo or b"{}")
    except ValueError:
        j = {}
    if cod != 200 or not j.get("access_token"):
        raise ErroCanva(f"o Canva recusou o acesso ({cod}): {j.get('error_description') or j.get('error') or corpo[:200]!r}")
    return j


def _guardar_token(j: dict) -> None:
    d = _ler()
    d["access_token"] = _fechar(j["access_token"])
    if j.get("refresh_token"):
        d["refresh_token"] = _fechar(j["refresh_token"])
    d["vence"] = time.time() + int(j.get("expires_in") or 3600) - 120
    d["erro"] = ""
    _gravar(d)


def concluir(state: str, code: str) -> dict:
    p = _PENDENTE.pop(state or "", None)
    if not p:
        raise ValueError("o pedido de conexão expirou: clique em Conectar de novo")
    j = _pedir_token({"grant_type": "authorization_code", "code": code, "redirect_uri": p["redirect"],
                      "code_verifier": p["verificador"]})
    _guardar_token(j)
    d = _ler()
    d["desde"] = time.time()
    _gravar(d)
    _SESSAO.clear()
    try:
        d["usuario"] = _nome_usuario()
        _gravar(d)
    except ErroCanva:
        pass
    return situacao()


class _TravaArquivo:
    """Só um processo renova o token por vez (a central e as ferramentas dos agentes usam o mesmo)."""

    def __enter__(self):
        _arq().parent.mkdir(parents=True, exist_ok=True)
        self.f = open(_arq().with_suffix(".lock"), "a+")
        try:
            import fcntl
            fcntl.flock(self.f, fcntl.LOCK_EX)
        except ImportError:                      # Windows: só a trava do processo
            pass
        return self

    def __exit__(self, *_):
        self.f.close()


def _token() -> str:
    with _TRAVA, _TravaArquivo():
        d = _ler()
        if not d.get("refresh_token"):
            raise ErroCanva("o Canva não está conectado: em Skills → Canva, clique em Conectar")
        if d.get("access_token") and time.time() < d.get("vence", 0):
            return _abrir(d["access_token"])
        try:
            j = _pedir_token({"grant_type": "refresh_token", "refresh_token": _abrir(d["refresh_token"])})
        except ErroCanva as e:
            d["erro"] = f"conecte de novo: {e}"
            _gravar(d)
            raise ErroCanva(f"o acesso ao Canva venceu: em Skills → Canva, clique em Conectar ({e})") from None
        _guardar_token(j)
        return j["access_token"]


# ── cliente MCP (Streamable HTTP) ──────────────────────────────────────────
def _resposta_rpc(cab: dict, corpo: bytes, ident: int) -> dict:
    tipo = {k.lower(): v for k, v in cab.items()}.get("content-type", "")
    if "text/event-stream" in tipo:
        achado = None
        for linha in corpo.decode("utf-8", "replace").splitlines():
            if linha.startswith("data:"):
                try:
                    j = json.loads(linha[5:].strip())
                except ValueError:
                    continue
                if isinstance(j, dict) and j.get("id") == ident:
                    achado = j
        if achado is None:
            raise ErroCanva("o Canva não respondeu a chamada")
        return achado
    return json.loads(corpo or b"{}")


def _post(msg: dict, sessao: str = "") -> tuple[int, dict, bytes]:
    cab = {"Authorization": f"Bearer {_token()}", "Content-Type": "application/json",
           "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": PROTOCOLO}
    if sessao:
        cab["Mcp-Session-Id"] = sessao
    return _http("POST", url_mcp(), json.dumps(msg).encode(), cab, timeout=180)


def _iniciar() -> str:
    cod, cab, corpo = _post({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": PROTOCOLO, "capabilities": {}, "clientInfo": {"name": "HAIZEN Atlas", "version": "1.0"}}})
    if cod == 401:
        d = _ler()
        d.pop("access_token", None)
        _gravar(d)
        raise ErroCanva("o Canva recusou o acesso: em Skills → Canva, clique em Conectar de novo")
    if cod >= 400:
        raise ErroCanva(f"o Canva recusou a conexão ({cod}): {corpo[:300]!r}")
    _resposta_rpc(cab, corpo, 1)
    sessao = {k.lower(): v for k, v in cab.items()}.get("mcp-session-id", "")
    _post({"jsonrpc": "2.0", "method": "notifications/initialized"}, sessao)
    _SESSAO["id"], _SESSAO["quando"] = sessao, time.time()
    return sessao


def _chamar(metodo: str, params: dict) -> dict:
    for tentativa in range(2):
        sessao = _SESSAO.get("id") if time.time() - _SESSAO.get("quando", 0) < 1800 and "quando" in _SESSAO else None
        if sessao is None:
            sessao = _iniciar()
        ident = secrets.randbelow(10**9) + 2
        cod, cab, corpo = _post({"jsonrpc": "2.0", "id": ident, "method": metodo, "params": params}, sessao)
        if cod in (400, 404) and tentativa == 0:          # sessão expirou no Canva: abre outra
            _SESSAO.clear()
            continue
        if cod == 401 and tentativa == 0:
            d = _ler()
            d.pop("access_token", None)
            _gravar(d)
            _SESSAO.clear()
            continue
        if cod == 429:
            raise ErroCanva("o Canva limitou as chamadas agora: espere 1 minuto")
        if cod >= 400:
            raise ErroCanva(f"o Canva recusou ({cod}): {corpo[:400]!r}")
        j = _resposta_rpc(cab, corpo, ident)
        if j.get("error"):
            raise ErroCanva(f"o Canva respondeu erro: {j['error'].get('message') or j['error']}")
        return j.get("result") or {}
    raise ErroCanva("não consegui falar com o Canva")


def ferramentas() -> list[dict]:
    r = _chamar("tools/list", {})
    return [{"nome": t.get("name"), "descricao": (t.get("description") or "")[:600],
             "parametros": t.get("inputSchema") or {}} for t in r.get("tools") or []]


def usar(nome: str, argumentos: dict | None = None) -> dict:
    r = _chamar("tools/call", {"name": nome, "arguments": argumentos or {}})
    textos = [c.get("text", "") for c in r.get("content") or [] if c.get("type") == "text"]
    saida = {"erro": bool(r.get("isError")), "texto": "\n".join(textos)}
    if r.get("structuredContent"):
        saida["dados"] = r["structuredContent"]
    return saida


def _nome_usuario() -> str:
    try:
        r = usar("get-user-profile") if any(t["nome"] == "get-user-profile" for t in ferramentas()) else {}
        return (r.get("texto") or "")[:80]
    except ErroCanva:
        return ""


# ── links públicos temporários (upload-asset-from-url) ─────────────────────
def _arq_links() -> Path:
    from core.data_paths import data_dir
    return Path(data_dir()) / "canva_links.json"


def link_publico(arquivo: Path, base: str = "") -> str:
    base = (base or os.environ.get("HAIZEN_URL_PUBLICA", "")).rstrip("/")
    if not base.startswith("https://"):
        raise ErroCanva("o Atlas precisa de endereço público (HAIZEN_URL_PUBLICA) para mandar arquivos ao Canva")
    arquivo = Path(arquivo).resolve()
    if not arquivo.is_file():
        raise ErroCanva(f"arquivo não encontrado: {arquivo}")
    try:
        links = json.loads(_arq_links().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        links = {}
    agora = time.time()
    links = {k: v for k, v in links.items() if v.get("vence", 0) > agora}
    token = secrets.token_urlsafe(32)
    links[token] = {"arquivo": str(arquivo), "vence": agora + VALIDADE_LINK}
    _arq_links().write_text(json.dumps(links), encoding="utf-8")
    return f"{base}/canva/arquivo/{token}/{urllib.parse.quote(arquivo.name)}"


def arquivo_do_link(token: str) -> Path | None:
    try:
        links = json.loads(_arq_links().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    v = links.get(token or "")
    if not v or v.get("vence", 0) < time.time():
        return None
    f = Path(v["arquivo"])
    return f if f.is_file() else None


def baixar(url: str, destino: Path) -> dict:
    """Baixa um arquivo exportado pelo Canva (os links assinados vencem logo)."""
    if not url.startswith("https://"):
        raise ErroCanva("só baixo links https")
    cod, cab, corpo = _http("GET", url, timeout=600)
    if cod != 200:
        raise ErroCanva(f"o link do Canva não abriu ({cod}): exporte de novo")
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(corpo)
    return {"arquivo": str(destino), "bytes": len(corpo)}

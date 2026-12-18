"""TikTok da HAIZEN pela API oficial (Login Kit + Content Posting API).

- Conectar: você cria o app em developers.tiktok.com, cola o Client key e o Client secret aqui (ficam
  criptografados) e autoriza no TikTok. O Atlas guarda o token também criptografado.
- Postar: o vídeo vai como RASCUNHO para a caixa de entrada do TikTok (Upload API, escopo video.upload);
  você abre o app, ajusta som/capa se quiser e publica. Postagem direta (video.publish) só funciona em
  público depois que o app passa na auditoria do TikTok; antes disso fica tudo privado.
- Curtir e comentar em outros perfis: não existe na API do TikTok. Isso fica na lista do dia.
"""
from __future__ import annotations

import json
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

AUTORIZAR = "https://www.tiktok.com/v2/auth/authorize/"
API = "https://open.tiktokapis.com/v2"
ESCOPOS = "user.info.basic,video.upload"
LIMITE_UM_PEDACO = 64 * 1024 * 1024
PEDACO = 10 * 1024 * 1024
_PENDENTE: dict = {}          # state -> {"redirect", "criado"}


class ErroTikTok(RuntimeError):
    pass


def _arq() -> Path:
    from core.data_paths import data_dir
    return Path(data_dir()) / "tiktok.json"


def _ler() -> dict:
    try:
        return json.loads(_arq().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _gravar(d: dict) -> None:
    _arq().write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def _abrir(v: str) -> str:
    from haizen import segredo
    try:
        return segredo.abrir(v) if v else ""
    except Exception:  # noqa: BLE001
        return ""


def _fechar(v: str) -> str:
    from haizen import segredo
    return segredo.fechar(v) if v else ""


def salvar_app(client_key: str, client_secret: str, contato: str = "") -> dict:
    d = _ler()
    if client_key.strip():
        d["client_key"] = _fechar(client_key.strip())
    if client_secret.strip():
        d["client_secret"] = _fechar(client_secret.strip())
    if contato is not None:
        d["contato"] = contato.strip()[:200]
    _gravar(d)
    return situacao()


def situacao() -> dict:
    d = _ler()
    return {"app": bool(d.get("client_key") and d.get("client_secret")), "conectado": bool(d.get("access_token")),
            "usuario": d.get("usuario") or "", "avatar": d.get("avatar") or "", "escopos": d.get("escopos") or "",
            "vence": d.get("refresh_vence", 0), "contato": d.get("contato", ""), "envios": (d.get("envios") or [])[:20],
            "pendentes": pendentes(d), "limite_pendentes": LIMITE_PENDENTES}


LIMITE_PENDENTES = 5


def pendentes(d: dict | None = None) -> int:
    """Envios das últimas 24 h que o TikTok ainda conta como pendentes (não publicados nem recusados)."""
    d = d if d is not None else _ler()
    agora = time.time()
    return sum(1 for e in d.get("envios") or [] if agora - e.get("quando", 0) < 86400
               and e.get("status") not in ("PUBLISH_COMPLETE", "FAILED"))


def url_autorizacao(redirect: str) -> str:
    d = _ler()
    chave = _abrir(d.get("client_key", ""))
    if not chave:
        raise ValueError("cole o Client key e o Client secret do app do TikTok antes de conectar")
    state = secrets.token_urlsafe(24)
    _PENDENTE[state] = {"redirect": redirect, "criado": time.time()}
    for k in [k for k, v in _PENDENTE.items() if time.time() - v["criado"] > 900]:
        _PENDENTE.pop(k, None)
    return AUTORIZAR + "?" + urllib.parse.urlencode({"client_key": chave, "scope": ESCOPOS, "response_type": "code",
                                                       "redirect_uri": redirect, "state": state})


def _http(metodo: str, url: str, corpo: bytes | None = None, cab: dict | None = None, timeout: int = 60) -> dict:
    req = urllib.request.Request(url, data=corpo, method=metodo, headers=cab or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            bruto = r.read()
    except urllib.error.HTTPError as e:
        bruto = e.read() or b"{}"
    except urllib.error.URLError as e:
        raise ErroTikTok(f"sem conexão com o TikTok: {e.reason}") from None
    try:
        j = json.loads(bruto or b"{}")
    except ValueError:
        raise ErroTikTok(f"resposta inesperada do TikTok: {bruto[:200]!r}") from None
    erro = j.get("error")
    if isinstance(erro, dict) and erro.get("code") not in (None, "ok"):
        raise ErroTikTok(_mensagem(erro.get("code"), erro.get("message")))
    if isinstance(erro, str) and erro:                  # endpoint de token responde assim
        raise ErroTikTok(f"{erro}: {j.get('error_description', '')}")
    return j


def _mensagem(cod: str, msg: str | None) -> str:
    textos = {
        "access_token_invalid": "o acesso ao TikTok venceu: conecte de novo",
        "scope_not_authorized": "o app não tem a permissão necessária: conecte de novo marcando todas as permissões",
        "spam_risk_too_many_pending_share": "já há 5 rascunhos esperando no TikTok nas últimas 24 h: publique ou apague alguns",
        "spam_risk_too_many_posts": "o TikTok limitou os envios de hoje",
        "unaudited_client_can_only_post_to_private_accounts": "o app ainda não passou na auditoria do TikTok: só posta em conta privada",
        "rate_limit_exceeded": "muitas chamadas seguidas: tente em 1 minuto",
    }
    return textos.get(cod, f"{cod}: {msg or ''}".strip(": "))


def concluir(state: str, code: str) -> dict:
    p = _PENDENTE.pop(state or "", None)
    if not p:
        raise ValueError("autorização expirada: clique em Conectar de novo")
    d = _ler()
    r = _http("POST", f"{API}/oauth/token/", urllib.parse.urlencode({
        "client_key": _abrir(d.get("client_key", "")), "client_secret": _abrir(d.get("client_secret", "")),
        "code": code, "grant_type": "authorization_code", "redirect_uri": p["redirect"]}).encode(),
        {"Content-Type": "application/x-www-form-urlencoded"})
    _guardar_token(d, r)
    try:
        u = usuario()
        d = _ler()
        d.update(usuario=u.get("display_name", ""), avatar=u.get("avatar_url", ""))
        _gravar(d)
    except ErroTikTok:
        pass
    return situacao()


def _guardar_token(d: dict, r: dict) -> None:
    if not r.get("access_token"):
        raise ErroTikTok("o TikTok não devolveu o acesso")
    agora = time.time()
    d.update(access_token=_fechar(r["access_token"]), refresh_token=_fechar(r.get("refresh_token", "")),
             vence=agora + int(r.get("expires_in") or 86400) - 120,
             refresh_vence=agora + int(r.get("refresh_expires_in") or 0), open_id=r.get("open_id", d.get("open_id", "")),
             escopos=r.get("scope", d.get("escopos", "")))
    _gravar(d)


def _token() -> str:
    d = _ler()
    if not d.get("access_token"):
        raise ErroTikTok("o TikTok não está conectado (Social → TikTok → Conectar)")
    if time.time() < float(d.get("vence") or 0):
        return _abrir(d["access_token"])
    r = _http("POST", f"{API}/oauth/token/", urllib.parse.urlencode({
        "client_key": _abrir(d.get("client_key", "")), "client_secret": _abrir(d.get("client_secret", "")),
        "grant_type": "refresh_token", "refresh_token": _abrir(d.get("refresh_token", ""))}).encode(),
        {"Content-Type": "application/x-www-form-urlencoded"})
    _guardar_token(d, r)
    return _abrir(_ler()["access_token"])


def _json(metodo: str, caminho: str, corpo: dict | None = None) -> dict:
    return _http(metodo, f"{API}{caminho}", json.dumps(corpo).encode() if corpo is not None else None,
                 {"Authorization": f"Bearer {_token()}", "Content-Type": "application/json; charset=UTF-8"})


def usuario() -> dict:
    return (_json("GET", "/user/info/?fields=open_id,avatar_url,display_name").get("data") or {}).get("user") or {}


def desconectar() -> None:
    d = _ler()
    for k in ("access_token", "refresh_token", "vence", "refresh_vence", "open_id", "usuario", "avatar", "escopos"):
        d.pop(k, None)
    _gravar(d)


def pedacos(tamanho: int) -> tuple[int, int]:
    """(chunk_size, total_chunk_count) pelas regras do TikTok: até 64 MB vai inteiro; acima, pedaços de 10 MB
    e o último leva o resto."""
    if tamanho <= LIMITE_UM_PEDACO:
        return tamanho, 1
    return PEDACO, tamanho // PEDACO


def enviar_rascunho(video: Path, referencia: str = "") -> dict:
    if pendentes() >= LIMITE_PENDENTES:
        raise ValueError("já há 5 vídeos esperando no TikTok nas últimas 24 h: publique ou descarte os que estão na "
                         "Caixa de entrada (ou espere 24 h) antes de mandar outro")
    """Manda o MP4 como rascunho para a caixa de entrada do TikTok da HAIZEN."""
    video = Path(video)
    if not video.is_file() or video.suffix.lower() not in (".mp4", ".mov", ".webm"):
        raise ValueError("escolha um vídeo MP4")
    tamanho = video.stat().st_size
    pedaco, total = pedacos(tamanho)
    r = _json("POST", "/post/publish/inbox/video/init/", {"source_info": {
        "source": "FILE_UPLOAD", "video_size": tamanho, "chunk_size": pedaco, "total_chunk_count": total}})
    dados = r.get("data") or {}
    url, pid = dados.get("upload_url"), dados.get("publish_id")
    if not url or not pid:
        raise ErroTikTok("o TikTok não abriu o envio")
    tipo = "video/mp4" if video.suffix.lower() != ".mov" else "video/quicktime"
    with video.open("rb") as f:
        for i in range(total):
            ini = i * pedaco
            fim = tamanho - 1 if i == total - 1 else ini + pedaco - 1
            f.seek(ini)
            bloco = f.read(fim - ini + 1)
            req = urllib.request.Request(url, data=bloco, method="PUT", headers={
                "Content-Type": tipo, "Content-Length": str(len(bloco)), "Content-Range": f"bytes {ini}-{fim}/{tamanho}"})
            try:
                with urllib.request.urlopen(req, timeout=300):
                    pass
            except urllib.error.HTTPError as e:
                if e.code not in (200, 201, 206):
                    raise ErroTikTok(f"o envio do vídeo parou no pedaço {i + 1} de {total} (HTTP {e.code})") from None
    d = _ler()
    d["envios"] = [{"publish_id": pid, "arquivo": video.name, "referencia": referencia[:120], "quando": time.time(),
                    "status": "PROCESSING_UPLOAD", "motivo": ""}, *(d.get("envios") or [])][:50]
    _gravar(d)
    acompanhar(pid)
    return {"publish_id": pid, "aviso": AVISO_CAIXA}


AVISO_CAIXA = ("O TikTok processa o vídeo e manda uma NOTIFICAÇÃO na Caixa de entrada do app (não aparece em Rascunhos). "
               "Toque nela para abrir a edição e publicar.")
STATUS = {"PROCESSING_UPLOAD": "TikTok processando o vídeo", "PROCESSING_DOWNLOAD": "TikTok processando o vídeo",
          "SEND_TO_USER_INBOX": "notificação enviada: abra a Caixa de entrada do TikTok e toque nela",
          "PUBLISH_COMPLETE": "publicado", "FAILED": "o TikTok recusou o vídeo", "ENVIANDO": "TikTok processando o vídeo"}
MOTIVOS = {
    "file_format_check_failed": "formato não aceito (use MP4 ou MOV em H.264)",
    "duration_check_failed": "duração fora do permitido pelo TikTok",
    "frame_rate_check_failed": "taxa de quadros fora do permitido (use 23 a 60 fps)",
    "picture_size_check_failed": "resolução fora do permitido (mínimo 360 px; ideal 1080x1920)",
    "video_pull_failed": "o TikTok não conseguiu baixar o vídeo",
    "internal": "erro interno do TikTok: tente de novo",
    "spam_risk_too_many_pending_share": "já há 5 vídeos esperando na Caixa de entrada nas últimas 24 h: publique ou descarte alguns",
    "spam_risk_user_banned_from_posting": "o TikTok bloqueou envios desta conta",
    "auth_removed": "o acesso do Atlas ao TikTok foi removido: conecte de novo",
    "user_not_found": "conta não encontrada",
}


def status(publish_id: str) -> dict:
    dados = _json("POST", "/post/publish/status/fetch/", {"publish_id": publish_id}).get("data") or {}
    s, motivo = dados.get("status") or "", dados.get("fail_reason") or ""
    d = _ler()
    for e in d.get("envios") or []:
        if e["publish_id"] == publish_id:
            e["status"], e["motivo"] = s or e.get("status", ""), MOTIVOS.get(motivo, motivo)
    _gravar(d)
    return {"status": s, "texto": STATUS.get(s, s), "motivo": MOTIVOS.get(motivo, motivo)}


def acompanhar(publish_id: str, vezes: int = 40, intervalo: float = 15) -> None:
    """Segue o processamento (até ~10 min) para mostrar quando a notificação chegou ou por que falhou."""
    import threading

    def _seguir():
        for _ in range(vezes):
            time.sleep(intervalo)
            try:
                r = status(publish_id)
            except Exception:  # noqa: BLE001
                continue
            if r["status"] in ("SEND_TO_USER_INBOX", "PUBLISH_COMPLETE", "FAILED"):
                if r["status"] == "FAILED":
                    try:
                        from haizen import notificar
                        notificar.avisar("TikTok recusou o vídeo", r["motivo"] or "sem motivo informado", "erro", "#/social")
                    except Exception:  # noqa: BLE001
                        pass
                return
    threading.Thread(target=_seguir, daemon=True, name=f"tiktok-{publish_id[-6:]}").start()

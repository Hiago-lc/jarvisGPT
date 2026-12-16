"""Social media operando: comentários, engajamento do dia e mural de referências.

Só pelas APIs oficiais e com você no controle:
- Comentários nos posts da HAIZEN: o Atlas puxa, o agente classifica e escreve a resposta. Você aprova
  (ou, se ligar, ele responde sozinho só os simples: elogio e dúvida comum). Responder curte o
  comentário junto. Spam só é ocultado com o seu OK.
- Engajamento do dia: uma lista curta de posts de contas de referência, clientes e parceiros, cada um
  com um comentário de verdade já escrito. Curtir é pela API (um toque seu); comentar em post de outra
  conta não existe na API: você copia e cola no app. Tem limite diário: robô curtindo e comentando em
  massa é o que o Instagram pune (e o risco é da conta da HAIZEN).
- Mural de referências (semanal): o que mais engajou nas contas de referência, por que funcionou e
  ideias adaptadas para a HAIZEN, que viram itens do calendário com um clique.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import threading
import time

from haizen import store
from haizen.social import instagram

PERMISSAO_COMENTARIOS = "instagram_manage_comments"
TIPOS = ("elogio", "duvida", "lead", "reclamacao", "spam", "outro")
_SCHEMA = """
CREATE TABLE IF NOT EXISTS social_comentarios (
    id TEXT PRIMARY KEY, media_id TEXT NOT NULL, permalink TEXT NOT NULL DEFAULT '', post TEXT NOT NULL DEFAULT '',
    usuario TEXT NOT NULL DEFAULT '', texto TEXT NOT NULL DEFAULT '', criado REAL NOT NULL DEFAULT 0,
    tipo TEXT NOT NULL DEFAULT '', delicado INTEGER NOT NULL DEFAULT 0, sugestao TEXT NOT NULL DEFAULT '',
    acao TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'novo', resposta TEXT NOT NULL DEFAULT '',
    curtido INTEGER NOT NULL DEFAULT 0, erro TEXT NOT NULL DEFAULT '', atualizado_em REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS social_engajamento (
    id INTEGER PRIMARY KEY, criado_em REAL NOT NULL, dia TEXT NOT NULL, rede TEXT NOT NULL DEFAULT 'instagram',
    conta TEXT NOT NULL DEFAULT '', media_id TEXT NOT NULL DEFAULT '', link TEXT NOT NULL DEFAULT '',
    resumo TEXT NOT NULL DEFAULT '', motivo TEXT NOT NULL DEFAULT '', comentario TEXT NOT NULL DEFAULT '',
    busca TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'sugerido', erro TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS social_mural (
    id INTEGER PRIMARY KEY, criado_em REAL NOT NULL, dados TEXT NOT NULL DEFAULT '{}', erro TEXT NOT NULL DEFAULT ''
);
"""
ESTADO = {"fazendo": "", "erro": "", "ultima_sync": 0.0, "ultima_sugestao": 0.0}
_TRAVA = threading.Lock()


def _con():
    con = store.conexao()
    return con


def _garantir(con) -> None:
    con.executescript(_SCHEMA)


def _social():
    import haizen.social as s
    return s


def config() -> dict:
    c = _social().config()
    return {"referencias": c.get("referencias") or [], "hashtags": c.get("hashtags") or [],
            "responder_sozinho": bool(c.get("responder_sozinho")), "engajamento_dia": int(c.get("engajamento_dia") or 12),
            "nicho": c.get("nicho") or "agência de marketing, branding, sites e tráfego pago"}


def salvar_config(m: dict) -> dict:
    s = _social()
    c = s.config()
    for k in ("referencias", "hashtags"):
        if k in m:
            itens = m[k] if isinstance(m[k], list) else re.split(r"[\s,;]+", str(m[k]))
            limpo = [re.sub(r"[^\w.]", "", str(x).strip().lstrip("@#").split("/")[0]).lower() for x in itens]
            c[k] = list(dict.fromkeys(x for x in limpo if x))[:30]
    if "responder_sozinho" in m:
        c["responder_sozinho"] = bool(m["responder_sozinho"])
    if "engajamento_dia" in m:
        c["engajamento_dia"] = max(3, min(25, int(m["engajamento_dia"] or 12)))
    if "nicho" in m:
        c["nicho"] = str(m["nicho"] or "").strip()[:200]
    s._gravar(c)
    return config()


# ── comentários nos posts da HAIZEN ───────────────────────────────────────────
def _ig() -> str:
    return _social()._ig()


def sincronizar_comentarios(posts: int = 12) -> int:
    """Puxa os comentários dos posts recentes. Devolve quantos novos chegaram."""
    ig = _ig()
    eu = (_social().config().get("username") or "").lower()
    novos = 0
    for m in instagram.posts(ig, posts, com_insights=False):
        if not m.get("comments_count"):
            continue
        r = instagram._get(f"{m['id']}/comments", limit=50,
                           fields="id,text,username,timestamp,like_count,replies.limit(20){id,username,text}")
        with store.conexao() as con:
            _garantir(con)
            for c in r.get("data") or []:
                if (c.get("username") or "").lower() == eu:
                    continue
                ja_respondido = any((x.get("username") or "").lower() == eu for x in (c.get("replies") or {}).get("data") or [])
                existe = con.execute("SELECT status FROM social_comentarios WHERE id=?", (c["id"],)).fetchone()
                if existe:
                    if ja_respondido and existe["status"] in ("novo", "sugerido"):
                        con.execute("UPDATE social_comentarios SET status='respondido_no_app', atualizado_em=? WHERE id=?",
                                    (time.time(), c["id"]))
                    continue
                quando = _ts(c.get("timestamp"))
                con.execute(
                    "INSERT INTO social_comentarios(id, media_id, permalink, post, usuario, texto, criado, status, atualizado_em)"
                    " VALUES(?,?,?,?,?,?,?,?,?)",
                    (c["id"], m["id"], m.get("permalink") or "", (m.get("caption") or "")[:300], c.get("username") or "",
                     (c.get("text") or "")[:2000], quando, "respondido_no_app" if ja_respondido else "novo", time.time()))
                novos += 0 if ja_respondido else 1
    ESTADO["ultima_sync"] = time.time()
    return novos


def _ts(t) -> float:
    try:
        return dt.datetime.strptime(str(t), "%Y-%m-%dT%H:%M:%S%z").timestamp()
    except (TypeError, ValueError):
        return time.time()


def comentarios(status: tuple = ("novo", "sugerido", "erro"), limite: int = 80) -> list[dict]:
    with store.conexao() as con:
        _garantir(con)
        q = f"SELECT * FROM social_comentarios WHERE status IN ({','.join('?' * len(status))}) ORDER BY criado DESC LIMIT ?"
        return [dict(r) for r in con.execute(q, (*status, limite))]


def _mudar(cid: str, **campos) -> dict:
    campos["atualizado_em"] = time.time()
    with store.conexao() as con:
        _garantir(con)
        con.execute(f"UPDATE social_comentarios SET {', '.join(f'{k}=?' for k in campos)} WHERE id=?",   # noqa: S608
                    (*campos.values(), cid))
        r = con.execute("SELECT * FROM social_comentarios WHERE id=?", (cid,)).fetchone()
    if r is None:
        raise KeyError("comentário não encontrado")
    return dict(r)


def prompt_respostas(lista: list[dict], username: str) -> str:
    s = _social()
    return "\n".join([
        s.PLAYBOOK.read_text(encoding="utf-8").split("## Como avaliar")[0].strip(), "",
        f"## Tarefa: responder comentários no Instagram da HAIZEN (@{username})",
        "Para cada comentário: classifique, diga se é delicado e escreva a resposta como a HAIZEN falaria.",
        "- Resposta curta (1 a 2 frases), natural, em português do Brasil, chamando pelo @ quando couber. No máximo 1 emoji.",
        "- Nunca invente preço, prazo, desconto ou promessa. Pergunta de preço/orçamento = lead: agradeça e chame para o direct/WhatsApp.",
        "- Reclamação, crítica, assunto pessoal ou jurídico = delicado (o dono responde com calma).",
        "- Spam (link estranho, 'promova seu perfil', golpe) = acao ocultar e sem resposta.",
        "- Elogio genérico ('top', emoji) = resposta curta de agradecimento.",
        "Comentários (JSON):", "```json",
        json.dumps([{"id": c["id"], "usuario": c["usuario"], "texto": c["texto"], "post": c["post"][:200]} for c in lista],
                   ensure_ascii=False, indent=1), "```",
        "Responda SÓ com JSON:", "```json",
        json.dumps({"respostas": [{"id": "id do comentário", "tipo": " | ".join(TIPOS), "delicado": False,
                                   "acao": "responder | curtir | ocultar | ignorar", "resposta": "texto ou vazio"}]},
                   ensure_ascii=False, indent=1), "```"])


def sugerir_respostas(chamar=None) -> int:
    """Uma chamada para todos os comentários novos (até 30). Responde sozinho os simples, se ligado."""
    novos = comentarios(("novo",), 30)
    if not novos:
        return 0
    s = _social()
    r = (chamar or (lambda p: s._claude(p, "respostas de comentários")))(prompt_respostas(novos, s.config().get("username", "")))
    ids = {c["id"] for c in novos}
    feitos = 0
    automatico = config()["responder_sozinho"]
    for x in r.get("respostas") or []:
        if x.get("id") not in ids:
            continue
        tipo = x.get("tipo") if x.get("tipo") in TIPOS else "outro"
        acao = x.get("acao") if x.get("acao") in ("responder", "curtir", "ocultar", "ignorar") else "responder"
        delicado = bool(x.get("delicado")) or tipo in ("reclamacao",)
        c = _mudar(x["id"], tipo=tipo, delicado=int(delicado), acao=acao, sugestao=str(x.get("resposta") or "")[:600],
                   status="sugerido")
        feitos += 1
        if automatico and not delicado and tipo in ("elogio", "duvida") and acao in ("responder", "curtir"):
            try:
                executar(c["id"])
            except Exception:  # noqa: BLE001 - fica na fila para você
                pass
    ESTADO["ultima_sugestao"] = time.time()
    return feitos


def executar(cid: str, texto: str | None = None, acao: str | None = None) -> dict:
    """Sua aprovação: curte e responde (ou só curte, ou oculta spam)."""
    with store.conexao() as con:
        _garantir(con)
        c = con.execute("SELECT * FROM social_comentarios WHERE id=?", (cid,)).fetchone()
    if c is None:
        raise KeyError("comentário não encontrado")
    c = dict(c)
    acao = acao or c["acao"] or "responder"
    ig = _ig()
    try:
        if acao == "ocultar":
            instagram._post(cid, hide="true")
            return _mudar(cid, status="oculto", erro="")
        if acao == "ignorar":
            return _mudar(cid, status="ignorado", erro="")
        curtido = c["curtido"]
        if not curtido:
            try:
                instagram._post(f"{ig}/likes", comment_id=cid)
                curtido = 1
            except instagram.ErroInstagram:
                curtido = 0                    # curtir é bônus: não impede a resposta
        if acao == "curtir":
            return _mudar(cid, curtido=curtido, status="curtido", erro="")
        msg = (texto if texto is not None else c["sugestao"]).strip()
        if not msg:
            raise ValueError("escreva a resposta antes de enviar")
        instagram._post(f"{cid}/replies", message=msg[:2000])
        return _mudar(cid, curtido=curtido, resposta=msg, status="respondido", erro="")
    except instagram.ErroInstagram as e:
        _mudar(cid, status="erro", erro=str(e)[:500])
        raise ValueError(str(e)) from None


def ignorar(cid: str) -> dict:
    return _mudar(cid, status="ignorado")


# ── engajamento do dia ────────────────────────────────────────────────────────
def _hoje() -> str:
    return dt.date.today().isoformat()


def lista_do_dia(dia: str | None = None) -> list[dict]:
    with store.conexao() as con:
        _garantir(con)
        return [dict(r) for r in con.execute("SELECT * FROM social_engajamento WHERE dia=? ORDER BY rede, id", (dia or _hoje(),))]


def _candidatos_instagram(cfg: dict) -> tuple[list[dict], list[str]]:
    """Posts recentes (até 5 dias) das contas de referência e das hashtags."""
    ig = _ig()
    avisos, posts = [], []
    limite = time.time() - 5 * 86400
    for u in cfg["referencias"][:15]:
        try:
            d = instagram.outro_perfil(ig, u, 6)
        except instagram.ErroInstagram as e:
            avisos.append(f"@{u}: {e}")
            continue
        for p in d.get("posts") or []:
            if _ts(p.get("timestamp")) >= limite:
                posts.append({"conta": d.get("username") or u, "media_id": p["id"], "link": p.get("permalink") or "",
                              "legenda": (p.get("caption") or "")[:400], "tipo": p.get("media_type"),
                              "curtidas": p.get("like_count"), "comentarios": p.get("comments_count")})
    for h in cfg["hashtags"][:5]:
        try:
            hid = (instagram._get("ig_hashtag_search", user_id=ig, q=h).get("data") or [{}])[0].get("id")
            if not hid:
                continue
            r = instagram._get(f"{hid}/top_media", user_id=ig, limit=15,
                               fields="id,caption,media_type,permalink,like_count,comments_count,timestamp")
        except instagram.ErroInstagram as e:
            avisos.append(f"#{h}: {e} (a busca por hashtag pede a revisão do app pela Meta)")
            break
        for p in r.get("data") or []:
            posts.append({"conta": f"#{h}", "media_id": p["id"], "link": p.get("permalink") or "",
                          "legenda": (p.get("caption") or "")[:400], "tipo": p.get("media_type"),
                          "curtidas": p.get("like_count"), "comentarios": p.get("comments_count")})
    return posts, avisos


def montar_lista(chamar=None, candidatos=None) -> dict:
    """A lista do dia (Instagram e TikTok) numa chamada ao Claude, com limite."""
    cfg = config()
    s = _social()
    ig_posts, avisos = candidatos if candidatos is not None else _candidatos_instagram(cfg)
    n = cfg["engajamento_dia"]
    prompt = "\n".join([
        s.PLAYBOOK.read_text(encoding="utf-8").split("## Como avaliar")[0].strip(), "",
        f"## Tarefa: lista de engajamento de hoje da HAIZEN (@{s.config().get('username', '')})",
        f"Nicho: {cfg['nicho']}. Objetivo: ser visto por potenciais clientes e parceiros com comentários que agregam,",
        "não spam. Escolha poucos e bons.",
        f"1. Instagram: escolha até {n} posts da lista abaixo (prefira os de contas da região, potenciais clientes e "
        "posts com conversa). Para cada um escreva um comentário ESPECÍFICO sobre o conteúdo (1 a 2 frases, sem "
        "autopromoção, sem link, sem 'confira nosso perfil', no máximo 1 emoji) e o motivo da escolha.",
        "2. TikTok: não há API para curtir ou comentar. Use a busca na web (no máximo 4 buscas) para ver o que está em "
        f"alta no nicho no Brasil esta semana e sugira até {max(3, n // 2)} buscas para o dono fazer no app (termo ou "
        "hashtag), com o tipo de vídeo a procurar e um modelo de comentário que agrega.",
        "Posts candidatos do Instagram:", "```json", json.dumps(ig_posts[:60], ensure_ascii=False)[:14000], "```",
        "Responda SÓ com JSON:", "```json",
        json.dumps({"instagram": [{"media_id": "id da lista", "comentario": "...", "motivo": "..."}],
                    "tiktok": [{"busca": "termo ou #hashtag", "resumo": "que vídeo procurar", "comentario": "modelo", "motivo": "..."}]},
                   ensure_ascii=False, indent=1), "```"])
    r = (chamar or (lambda p: s._claude(p, "engajamento do dia", web=True)))(prompt)
    por_id = {p["media_id"]: p for p in ig_posts}
    agora, dia = time.time(), _hoje()
    with store.conexao() as con:
        _garantir(con)
        con.execute("DELETE FROM social_engajamento WHERE dia=? AND status='sugerido'", (dia,))
        for x in (r.get("instagram") or [])[:n]:
            p = por_id.get(str(x.get("media_id")))
            if not p:
                continue
            con.execute("INSERT INTO social_engajamento(criado_em, dia, rede, conta, media_id, link, resumo, motivo, comentario)"
                        " VALUES(?,?,?,?,?,?,?,?,?)",
                        (agora, dia, "instagram", p["conta"], p["media_id"], p["link"], p["legenda"][:200],
                         str(x.get("motivo") or "")[:300], str(x.get("comentario") or "")[:400]))
        for x in (r.get("tiktok") or [])[:max(3, n // 2)]:
            busca = str(x.get("busca") or "").strip()
            if not busca:
                continue
            link = "https://www.tiktok.com/search?q=" + __import__("urllib.parse").parse.quote(busca)
            con.execute("INSERT INTO social_engajamento(criado_em, dia, rede, busca, link, resumo, motivo, comentario)"
                        " VALUES(?,?,?,?,?,?,?,?)",
                        (agora, dia, "tiktok", busca[:120], link, str(x.get("resumo") or "")[:300],
                         str(x.get("motivo") or "")[:300], str(x.get("comentario") or "")[:400]))
    c = s.config()
    c["engajamento_montado"] = dia
    s._gravar(c)
    return {"itens": lista_do_dia(), "avisos": avisos}


def acao_engajamento(eid: int, acao: str) -> dict:
    """curtir (API, Instagram), feito (você comentou/interagiu no app), pular."""
    with store.conexao() as con:
        _garantir(con)
        e = con.execute("SELECT * FROM social_engajamento WHERE id=?", (int(eid),)).fetchone()
    if e is None:
        raise KeyError("item não encontrado")
    e = dict(e)
    novo, erro = e["status"], ""
    if acao == "curtir":
        if e["rede"] != "instagram" or not e["media_id"]:
            raise ValueError("só dá para curtir pela API no Instagram")
        hoje = [x for x in lista_do_dia(e["dia"]) if x["status"] in ("curtido", "feito")]
        if len(hoje) >= config()["engajamento_dia"]:
            raise ValueError("limite de hoje atingido: amanhã tem mais (é o que mantém a conta segura)")
        try:
            instagram._post(f"{_ig()}/likes", media_id=e["media_id"])
            novo = "curtido" if e["status"] != "feito" else "feito"
        except instagram.ErroInstagram as ex:
            novo, erro = "erro", str(ex)[:400]
    elif acao == "feito":
        novo = "feito"
    elif acao == "pular":
        novo = "pulado"
    else:
        raise ValueError("ação inválida")
    with store.conexao() as con:
        con.execute("UPDATE social_engajamento SET status=?, erro=? WHERE id=?", (novo, erro, int(eid)))
    if erro:
        raise ValueError(erro)
    return {**e, "status": novo}


# ── mural de referências ──────────────────────────────────────────────────────
def montar_mural(chamar=None, perfis=None) -> dict:
    cfg = config()
    s = _social()
    ig = _ig() if perfis is None else ""
    dados, avisos = [], []
    for u in cfg["referencias"][:12] if perfis is None else []:
        try:
            d = instagram.outro_perfil(ig, u, 25)
        except instagram.ErroInstagram as e:
            avisos.append(f"@{u}: {e}")
            continue
        perfis_ = d
        seg = max(1, d.get("followers_count") or 1)
        for p in d.get("posts") or []:
            inter = (p.get("like_count") or 0) + (p.get("comments_count") or 0)
            dados.append({"conta": d.get("username"), "seguidores": seg, "link": p.get("permalink"), "tipo": p.get("media_type"),
                          "produto": p.get("media_product_type"), "data": (p.get("timestamp") or "")[:10],
                          "legenda": (p.get("caption") or "")[:500], "interacoes": inter,
                          "taxa": round(inter / seg * 100, 2), "imagem": p.get("thumbnail_url") or p.get("media_url") or ""})
    if perfis is not None:
        dados = perfis
    dados.sort(key=lambda x: -x["taxa"])
    top = dados[:15]
    prompt = "\n".join([
        s.PLAYBOOK.read_text(encoding="utf-8"), "",
        "## Tarefa: mural de referências da semana",
        "Abaixo, os posts que mais engajaram (interações ÷ seguidores) nas contas de referência. Explique o padrão e "
        "traga ideias ADAPTADAS para a HAIZEN (não copie). Use também a busca na web (no máximo 3 buscas) para trazer "
        "2 tendências de TikTok/Reels do nicho no Brasil nesta semana.",
        "```json", json.dumps(top, ensure_ascii=False)[:14000], "```",
        "Responda SÓ com JSON:", "```json",
        json.dumps({"padroes": ["o que os melhores têm em comum (3 a 5 itens)"],
                    "destaques": [{"link": "link do post", "por_que": "1 a 2 frases"}],
                    "tendencias": [{"rede": "tiktok | instagram", "o_que": "...", "como_usar": "..."}],
                    "ideias": [s._ITEM_JSON]}, ensure_ascii=False, indent=1), "```"])
    r = (chamar or (lambda p: s._claude(p, "mural de referências", web=True)))(prompt)
    mural = {"padroes": r.get("padroes") or [], "destaques": r.get("destaques") or [], "tendencias": r.get("tendencias") or [],
             "ideias": r.get("ideias") or [], "top": top, "avisos": avisos}
    with store.conexao() as con:
        _garantir(con)
        cur = con.execute("INSERT INTO social_mural(criado_em, dados) VALUES(?,?)", (time.time(), json.dumps(mural, ensure_ascii=False)))
    return {"id": cur.lastrowid, **mural}


def mural() -> dict | None:
    with store.conexao() as con:
        _garantir(con)
        r = con.execute("SELECT * FROM social_mural ORDER BY id DESC LIMIT 1").fetchone()
    return {"id": r["id"], "criado_em": r["criado_em"], **json.loads(r["dados"])} if r else None


def ideia_para_calendario(i: int) -> dict:
    m = mural()
    if not m or not 0 <= int(i) < len(m["ideias"]):
        raise KeyError("ideia não encontrada")
    return _social().criar_item(m["ideias"][int(i)], "referência")


# ── rodadas ───────────────────────────────────────────────────────────────────
def _limite_deixa() -> bool:
    try:
        from haizen import economia
        return not economia.decisao().get("so_urgentes")
    except Exception:  # noqa: BLE001
        return True


def em_segundo_plano(fazer, rotulo: str) -> None:
    if ESTADO["fazendo"]:
        raise RuntimeError(f"já estou {ESTADO['fazendo']}: espere terminar")

    def _rodar():
        ESTADO.update(fazendo=rotulo, erro="")
        try:
            fazer()
        except Exception as e:  # noqa: BLE001
            ESTADO["erro"] = str(e)[:500]
            print(f"[Social] {rotulo}: {e}")
        finally:
            ESTADO["fazendo"] = ""
    threading.Thread(target=_rodar, daemon=True, name="social-engajamento").start()


def passo_da_agenda() -> None:
    """Chamado a cada minuto pela agenda da Social."""
    s = _social()
    c = s.config()
    if not c.get("ig_id") or not instagram.token():
        return
    agora = time.time()
    if agora - ESTADO["ultima_sync"] >= 15 * 60:
        try:
            sincronizar_comentarios()
        except Exception as e:  # noqa: BLE001
            ESTADO["ultima_sync"] = agora
            ESTADO["erro"] = f"comentários: {e}"[:300]
    from haizen import executor
    if ESTADO["fazendo"] or not executor.claude_disponivel() or not _limite_deixa():
        return
    if comentarios(("novo",), 1) and agora - ESTADO["ultima_sugestao"] >= 30 * 60:
        ESTADO["ultima_sugestao"] = agora
        em_segundo_plano(sugerir_respostas, "escrevendo respostas")
        return
    hora = dt.datetime.now().strftime("%H:%M")
    if c.get("engajamento_montado") != _hoje() and hora >= c.get("horario", "08:00") and config()["referencias"]:
        c["engajamento_montado"] = _hoje()          # uma tentativa por dia
        s._gravar(c)
        em_segundo_plano(montar_lista, "montando o engajamento do dia")


def resumo() -> dict:
    return {"comentarios": comentarios(), "respondidos": comentarios(("respondido", "curtido", "oculto"), 20),
            "lista": lista_do_dia(), "mural": mural(), "config": config(), "estado": dict(ESTADO)}

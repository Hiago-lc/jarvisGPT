"""Memória por cliente: o que o dono da HAIZEN ensinou sobre cada cliente, em forma de regra.

Cada ajuste pedido na revisão, cada observação ao aprovar e cada coisa contada ao Atlas vira
uma REGRA geral ("Nunca cortar a peça de roupa no recorte"), não a frase solta do dia ("refaz,
cortou a calça de novo"). Quem transforma é uma chamada rápida ao Claude (modelo leve); sem ela, a
frase entra como nota. Regra repetida não duplica: ganha +1 em "vezes" e passa a vir marcada como
erro recorrente. Os agentes recebem as regras no prompt e o revisor de qualidade confere cada uma.

Fica no banco (por cliente), então vale também para cliente sem pasta ligada. O guia antigo em
arquivo (_GUIA DA MARCA) é importado uma vez como notas.
"""
from __future__ import annotations

import json
import re
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from haizen import store

TIPOS = ("regra", "estilo", "nota")
_SQL = """
CREATE TABLE IF NOT EXISTS memoria (
    id INTEGER PRIMARY KEY,
    cliente_id INTEGER NOT NULL,
    tipo TEXT NOT NULL DEFAULT 'regra',
    texto TEXT NOT NULL,
    origem TEXT NOT NULL DEFAULT '',
    trabalho_id INTEGER,
    vezes INTEGER NOT NULL DEFAULT 1,
    ativo INTEGER NOT NULL DEFAULT 1,
    criado_em REAL NOT NULL,
    atualizado_em REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS memoria_cliente ON memoria(cliente_id, ativo);
"""


_PRONTO: set[str] = set()


@contextmanager
def _con():
    with store.conexao() as con:
        chave = str(store.caminho_banco())
        if chave not in _PRONTO:
            con.executescript(_SQL)
            _PRONTO.add(chave)
        yield con


def _norm(t: str) -> str:
    return re.sub(r"[^\w ]+", "", " ".join((t or "").lower().split()))


def listar(cliente_id: int, todas: bool = False) -> list[dict]:
    _importar_guia_antigo(cliente_id)
    with _con() as con:
        rows = con.execute(
            "SELECT * FROM memoria WHERE cliente_id=?" + ("" if todas else " AND ativo=1") +
            " ORDER BY CASE tipo WHEN 'regra' THEN 0 WHEN 'estilo' THEN 1 ELSE 2 END, vezes DESC, atualizado_em DESC",
            (cliente_id,)).fetchall()
    return [dict(r) for r in rows]


def adicionar(cliente_id: int, texto: str, tipo: str = "regra", origem: str = "", trabalho_id: int | None = None) -> dict:
    texto = " ".join((texto or "").split())[:400]
    if not texto:
        raise ValueError("escreva a regra")
    tipo = tipo if tipo in TIPOS else "regra"
    agora = time.time()
    with _con() as con:
        for r in con.execute("SELECT id, texto FROM memoria WHERE cliente_id=? AND ativo=1", (cliente_id,)).fetchall():
            if _norm(r["texto"]) == _norm(texto):          # já sabia: reforça
                con.execute("UPDATE memoria SET vezes=vezes+1, atualizado_em=? WHERE id=?", (agora, r["id"]))
                return dict(con.execute("SELECT * FROM memoria WHERE id=?", (r["id"],)).fetchone())
        cur = con.execute("INSERT INTO memoria (cliente_id, tipo, texto, origem, trabalho_id, criado_em, atualizado_em) "
                          "VALUES (?,?,?,?,?,?,?)", (cliente_id, tipo, texto, origem[:120], trabalho_id, agora, agora))
        return dict(con.execute("SELECT * FROM memoria WHERE id=?", (cur.lastrowid,)).fetchone())


def reforcar(item_id: int) -> None:
    with _con() as con:
        con.execute("UPDATE memoria SET vezes=vezes+1, atualizado_em=? WHERE id=?", (time.time(), item_id))


def editar(item_id: int, texto: str | None = None, tipo: str | None = None) -> dict:
    with _con() as con:
        r = con.execute("SELECT * FROM memoria WHERE id=?", (item_id,)).fetchone()
        if r is None:
            raise KeyError(f"não existe o item {item_id}")
        novo_texto = " ".join((texto if texto is not None else r["texto"]).split())[:400]
        if not novo_texto:
            raise ValueError("escreva a regra")
        con.execute("UPDATE memoria SET texto=?, tipo=?, atualizado_em=? WHERE id=?",
                    (novo_texto, tipo if tipo in TIPOS else r["tipo"], time.time(), item_id))
        return dict(con.execute("SELECT * FROM memoria WHERE id=?", (item_id,)).fetchone())


def apagar(item_id: int) -> None:
    with _con() as con:
        con.execute("UPDATE memoria SET ativo=0, atualizado_em=? WHERE id=?", (time.time(), item_id))


# ── O que vai para o agente e para o revisor ─────────────────────────────────────────────────
def para_prompt(cliente_id: int | None, limite: int = 40) -> str:
    if not cliente_id:
        return ""
    itens = listar(cliente_id)[:limite]
    if not itens:
        return ""
    cli = store.cliente_por_id(cliente_id) or {}
    nome = cli.get("nome") or "este cliente"
    linhas = [f"## Memória do cliente {nome} (aprendido com as revisões do dono da HAIZEN: OBRIGATÓRIO)",
              "Cada regra abaixo já custou uma revisão. Releia antes de entregar e confira uma por uma."]
    for tipo, titulo in (("regra", "Regras"), ("estilo", "Estilo e preferências"), ("nota", "Notas")):
        grupo = [i for i in itens if i["tipo"] == tipo]
        if not grupo:
            continue
        linhas.append(f"### {titulo}")
        for i in grupo:
            alerta = f" ⚠ JÁ PEDIDO {i['vezes']} VEZES — erro recorrente" if i["vezes"] >= 2 else ""
            linhas.append(f"- {i['texto']}{alerta}")
    return "\n".join(linhas)


def regras_para_checagem(cliente_id: int | None) -> list[str]:
    if not cliente_id:
        return []
    return [i["texto"] for i in listar(cliente_id) if i["tipo"] in ("regra", "estilo")][:25]


# ── Transformar uma revisão em regra ─────────────────────────────────────────────────────────
_PROMPT = """Você mantém a memória de um cliente de uma agência de marketing. O dono da agência acabou de
{como} no trabalho "{titulo}" (agente: {agente}). O que ele escreveu:
<<<{nota}>>>

Regras que já existem para este cliente (id: texto):
{existentes}

Transforme o que ele escreveu em UMA regra geral, curta (até 25 palavras), no imperativo, que valha
para as próximas peças deste cliente (não descreva só este trabalho). Exemplos: "Nunca cortar a peça
de roupa no recorte do produto." / "Usar no máximo 6 blocos de texto por arte." / "Narração sempre
com voz masculina e tom animado."
Se for a mesma ideia de uma regra existente, responda reforcar com o id dela.
Se não houver nada que valha para o futuro (ex.: "ok", "trocar a data para 12/02"), responda ignorar.
tipo: "regra" (sempre/nunca, erro a evitar), "estilo" (gosto visual/tom) ou "nota" (fato do cliente).

Responda SÓ com JSON: {{"acao": "nova"|"reforcar"|"ignorar", "id": <id ou null>, "tipo": "...", "regra": "..."}}"""


def _json(texto: str) -> dict:
    m = re.search(r"\{.*\}", texto or "", re.S)
    try:
        return json.loads(m.group(0)) if m else {}
    except ValueError:
        return {}


def destilar(cliente_id: int, nota: str, como: str, titulo: str = "", agente: str = "",
             trabalho_id: int | None = None, perguntar=None) -> dict | None:
    """Vira regra (ou reforça uma existente). `perguntar(prompt) -> texto` é a chamada ao Claude
    (trocável nos testes). Sem resposta útil, guarda a frase como nota."""
    nota = " ".join((nota or "").split())
    if not nota or not cliente_id:
        return None
    existentes = listar(cliente_id)
    lista = "\n".join(f"{i['id']}: {i['texto']}" for i in existentes[:40]) or "(nenhuma)"
    resposta = {}
    try:
        perguntar = perguntar or _perguntar_claude
        resposta = _json(perguntar(_PROMPT.format(como=como, titulo=titulo or "-", agente=agente or "-",
                                                  nota=nota[:1500], existentes=lista)))
    except Exception as e:  # noqa: BLE001 - sem o Claude, guarda como nota
        print(f"[HAIZEN] memória: não consegui resumir a revisão ({e})")
    acao = resposta.get("acao")
    if acao == "ignorar":
        return None
    if acao == "reforcar" and resposta.get("id") in {i["id"] for i in existentes}:
        reforcar(int(resposta["id"]))
        return {"acao": "reforcar", "id": int(resposta["id"])}
    regra = (resposta.get("regra") or "").strip()
    if acao == "nova" and regra:
        item = adicionar(cliente_id, regra, resposta.get("tipo") or "regra", f"{como}: {titulo}"[:120], trabalho_id)
        return {"acao": "nova", **item}
    item = adicionar(cliente_id, nota, "nota", f"{como}: {titulo}"[:120], trabalho_id)
    return {"acao": "nota", **item}


def _perguntar_claude(prompt: str) -> str:
    from haizen import executor, uso
    pasta = store.caminho_banco().parent / "memoria"
    r = executor.rodar_claude(["-p", "Responda só com o JSON pedido na entrada.", "--output-format", "json",
                               "--permission-mode", "dontAsk", "--model", uso.modelo("memoria") or "haiku"],
                              prompt, pasta, 180, origem="memoria", referencia="memória do cliente")
    return r.get("result") or ""


def aprender_depois(t: dict, nota: str, como: str) -> None:
    """Chamado ao aprovar com observação ou pedir ajuste: resume em segundo plano (o clique não espera)."""
    if not (nota or "").strip() or not t.get("cliente_id"):
        return

    def rodar():
        try:
            destilar(t["cliente_id"], nota, como, t.get("titulo") or "", t.get("agente") or "", t.get("id"))
        except Exception as e:  # noqa: BLE001
            print(f"[HAIZEN] memória: {e}")
    threading.Thread(target=rodar, daemon=True, name="memoria").start()


# ── Guia antigo em arquivo (importado uma vez) ───────────────────────────────────────────────
_importados: set[int] = set()


def _importar_guia_antigo(cliente_id: int) -> None:
    if cliente_id in _importados:
        return
    _importados.add(cliente_id)
    try:
        from haizen.producao import guia
        marca = store.pasta_da_marca(cliente_id, "")
        if not marca or not Path(marca).is_dir():
            return
        texto = guia.ler_guia(Path(marca))
        with _con() as con:
            ja = con.execute("SELECT COUNT(*) FROM memoria WHERE cliente_id=? AND origem='guia antigo'", (cliente_id,)).fetchone()[0]
        if ja or not texto:
            return
        for linha in texto.splitlines():
            m = re.match(r"-\s*(?:\d{2}/\d{2}/\d{4})?\s*(?:\([^)]*\))?\s*:?\s*(.+)", linha.strip())
            if m and linha.strip().startswith("-") and len(m.group(1)) > 3:
                adicionar(cliente_id, m.group(1), "nota", "guia antigo")
    except Exception as e:  # noqa: BLE001
        print(f"[HAIZEN] memória: não importei o guia antigo ({e})")

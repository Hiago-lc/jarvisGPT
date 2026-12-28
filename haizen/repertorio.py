"""Repertório visual: as referências que o dono escolhe e a memória do que já foi feito.

Os agentes de criação repetiam a mesma peça por quatro motivos: a busca devolvia sempre os mesmos
primeiros resultados, a última peça aprovada virava molde, ninguém anotava que layout já tinha sido
usado e as referências do dono se perdiam no pedido. Aqui ficam:

- BIBLIOTECA: referências guardadas (busca no Pinterest/Behance/Dribbble/Designspiration, link ou
  print), por cliente ou para todos. Em cada trabalho entram as que combinam, revezando: as menos
  usadas primeiro. Viram a prancha do dono, que é a régua da checagem de qualidade.
- ASSINATURAS: a "receita" de cada peça entregue (composição, título, fundo, recurso, cor). A peça
  nova precisa mudar pelo menos 3 das 5; a comparação é feita pelo código, não por opinião.
- DESAFIO: uma técnica diferente por trabalho, sorteada entre as menos usadas pelo cliente.
"""
from __future__ import annotations

import ipaddress
import json
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlparse

from haizen import store

_SQL = """
CREATE TABLE IF NOT EXISTS repertorio (
    id INTEGER PRIMARY KEY, criado_em REAL NOT NULL, cliente_id INTEGER, tipo TEXT NOT NULL DEFAULT 'post',
    titulo TEXT NOT NULL DEFAULT '', link TEXT NOT NULL DEFAULT '', nota TEXT NOT NULL DEFAULT '',
    arquivos TEXT NOT NULL DEFAULT '[]', usos INTEGER NOT NULL DEFAULT 0, ultimo_uso REAL NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'pronta', erro TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS assinaturas (
    trabalho_id INTEGER PRIMARY KEY, criado_em REAL NOT NULL, cliente_id INTEGER, projeto_id INTEGER,
    agente TEXT NOT NULL DEFAULT '', titulo TEXT NOT NULL DEFAULT '', desafio TEXT NOT NULL DEFAULT '',
    dados TEXT NOT NULL DEFAULT '{}', referencias TEXT NOT NULL DEFAULT '[]'
);
"""
TIPOS = {"post": "Post e anúncio", "identidade": "Logo e identidade", "video": "Vídeo", "site": "Site"}
_TIPO_DO_AGENTE = {"criativos": "post", "social": "post", "designer": "identidade", "video": "video", "dev": "site"}
CAMPOS = ("composição", "título", "fundo", "recurso", "cor")
IMAGENS = (".jpg", ".jpeg", ".png", ".webp")

DESAFIOS = {
    "post": (
        "Título gigante cortado pela borda da peça, legível mesmo cortado", "Herói visto de cima (flat lay), com os objetos formando a moldura do texto",
        "Texto atrás e na frente do herói ao mesmo tempo (profundidade em 3 planos)", "Uma única cor em toda a peça, com variações de luz, e só um ponto de contraste",
        "Peça dividida em duas metades que contam antes/depois ou pergunta/resposta", "Close extremo: um detalhe do produto ou lugar ocupando 80% da peça",
        "Formato de objeto real: bilhete, etiqueta, cardápio, passaporte, jornal, recibo", "Colagem: recortes de papel com borda irregular, fita e sombras reais",
        "Escala surreal: objeto pequeno gigante, ou pessoa minúscula na cena", "Tipografia como imagem: a palavra principal feita do material do tema",
        "Moldura quebrada: o herói atravessa a borda e sai do quadro", "Grade modular (bento) com módulos de tamanhos bem diferentes",
        "Luz dramática lateral e fundo quase preto, com a cor da marca só na luz", "Diagonal forte: toda a composição inclinada no mesmo ângulo",
        "Ponto de vista em primeira pessoa (mãos, janela do avião, volante, mesa)", "Muito espaço vazio e um elemento pequeno no lugar inesperado",
        "Sequência: o mesmo herói em 3 momentos na mesma arte", "Traço à mão por cima da foto (setas, círculos, anotações)",
        "Reflexo ou janela: a mensagem aparece dentro de um vidro, espelho ou tela", "Padronagem da marca em escala enorme como cenário"),
    "identidade": (
        "Símbolo por espaço negativo: a segunda leitura aparece no vazio", "Uma letra do nome modificada por uma única intervenção",
        "Símbolo de um traço contínuo", "Sistema modular: 3 formas geométricas que geram logo, ícones e padronagem",
        "Logo responsivo: a mesma ideia em 4 níveis de detalhe", "Tipografia desenhada do zero, com um corte que se repete em todas as letras",
        "Símbolo tirado de um gesto ou ferramenta real do negócio", "Marca que se move: o símbolo nasce de uma ação (abrir, girar, crescer)",
        "Selo ou emblema contemporâneo, sem ornamento antigo", "Paleta inesperada para o nicho, justificada pela concorrência"),
    "video": (
        "Abrir pelo final e voltar", "Uma tomada só, com a câmera virtual atravessando os elementos", "Cortes por forma: um objeto vira o próximo",
        "Tipografia cinética comandando o ritmo, foto só como textura", "Ritmo contrastado: 3 cortes rápidos e uma pausa longa",
        "Tela dividida que se reorganiza a cada cena", "Zoom infinito de um detalhe para o outro", "Stop motion: 12 quadros por segundo com recortes de papel",
        "Contagem ou lista em que cada item muda o cenário", "Som guiando a imagem: cada batida move um elemento",
        "Mudança de escala: do macro ao plano aberto", "Interface: a história acontece dentro de um celular, mapa ou conversa"),
}
_TRAVA = threading.Lock()
_BUSCA: dict = {"id": "", "tema": "", "fazendo": False, "itens": [], "falhas": {}, "erro": ""}
_PRONTO: set[str] = set()


def raiz() -> Path:
    from core.data_paths import data_dir
    d = Path(data_dir()) / "repertorio"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _con():
    con = store.conexao()
    return con


def _garantir(con) -> None:
    con.executescript(_SQL)


def _linha(r) -> dict:
    d = dict(r)
    d["arquivos"] = [a for a in json.loads(d["arquivos"] or "[]") if Path(a).is_file()]
    return d


def listar(cliente_id: int | None = None) -> list[dict]:
    """Tudo, ou as do cliente mais as que valem para todos."""
    with _con() as con:
        _garantir(con)
        if cliente_id:
            rows = con.execute("SELECT * FROM repertorio WHERE cliente_id=? OR cliente_id IS NULL ORDER BY id DESC", (int(cliente_id),))
        else:
            rows = con.execute("SELECT * FROM repertorio ORDER BY id DESC")
        return [_linha(r) for r in rows.fetchall()]


def obter(rid: int) -> dict:
    with _con() as con:
        _garantir(con)
        r = con.execute("SELECT * FROM repertorio WHERE id=?", (int(rid),)).fetchone()
    if r is None:
        raise KeyError(f"não existe a referência {rid}")
    return _linha(r)


def _criar(cliente_id, tipo: str, titulo: str, link: str, nota: str, status: str = "pronta") -> int:
    if cliente_id and store.cliente_por_id(int(cliente_id)) is None:
        raise KeyError(f"não existe o cliente {cliente_id}")
    with _con() as con:
        _garantir(con)
        return con.execute("INSERT INTO repertorio(criado_em, cliente_id, tipo, titulo, link, nota, status) VALUES(?,?,?,?,?,?,?)",
                           (time.time(), int(cliente_id) if cliente_id else None, tipo if tipo in TIPOS else "post",
                            titulo.strip()[:120], link.strip()[:600], " ".join(nota.split())[:600], status)).lastrowid


def _mudar(rid: int, **c) -> dict:
    if "arquivos" in c:
        c["arquivos"] = json.dumps(c["arquivos"], ensure_ascii=False)
    with _con() as con:
        _garantir(con)
        con.execute(f"UPDATE repertorio SET {', '.join(f'{k}=?' for k in c)} WHERE id=?", (*c.values(), int(rid)))
    return obter(rid)


def _copiar_imagens(rid: int, origens: list[Path], maximo: int = 12) -> list[str]:
    """Guarda como JPG leve (o agente abre todas) e descarta o que não é imagem ou é pequeno demais."""
    from PIL import Image
    destino = raiz() / "biblioteca" / str(rid)
    destino.mkdir(parents=True, exist_ok=True)
    feitos = []
    for o in origens:
        if len(feitos) >= maximo:
            break
        try:
            with Image.open(o) as im:
                im = im.convert("RGB")
                if min(im.size) < 250:
                    continue
                im.thumbnail((1400, 2200))
                alvo = destino / f"{len(feitos) + 1:02d}.jpg"
                im.save(alvo, "JPEG", quality=86)
                feitos.append(str(alvo))
        except Exception:  # noqa: BLE001 - uma imagem ruim não perde as outras
            continue
    return feitos


def adicionar_arquivos(ids: list, cliente_id=None, tipo: str = "post", nota: str = "", titulo: str = "") -> dict:
    """Prints enviados pelo dono."""
    from haizen.central import anexos
    origens = [Path(anexos.caminho(str(i))) for i in ids]
    rid = _criar(cliente_id, tipo, titulo or "Print enviado", "", nota)
    feitos = _copiar_imagens(rid, origens)
    if not feitos:
        apagar(rid)
        raise ValueError("não consegui abrir como imagem: envie PNG ou JPG")
    return _mudar(rid, arquivos=feitos)


def _url_publica(url: str) -> str:
    """Só endereço público da internet: o navegador roda dentro do servidor."""
    url = url.strip()
    if url and "://" not in url:
        url = "https://" + url
    p = urlparse(url)
    host = (p.hostname or "").lower()
    try:
        interno = not ipaddress.ip_address(host).is_global
    except ValueError:
        interno = host == "localhost" or "." not in host or host.endswith((".local", ".internal", ".localhost"))
    if p.scheme not in ("http", "https") or not host or interno or p.username:
        raise ValueError("cole o link completo da referência (https://...)")
    return url


def adicionar_link(url: str, cliente_id=None, tipo: str = "post", nota: str = "", esperar: bool = False) -> dict:
    """Abre o link (projeto do Behance, pin, Dribbble), baixa as peças em alta e guarda."""
    url = _url_publica(url)
    rid = _criar(cliente_id, tipo, urlparse(url).hostname.removeprefix("www."), url, nota, "abrindo")
    if esperar:
        _abrir_link(rid, url)
    else:
        threading.Thread(target=_abrir_link, args=(rid, url), daemon=True, name=f"ref-{rid}").start()
    return obter(rid)


def _visual(*args: str, timeout: int = 400) -> str:
    from haizen.producao import visual
    r = subprocess.run([sys.executable, str(Path(visual.__file__)), *args], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=timeout, stdin=subprocess.DEVNULL)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout or "falhou").strip().splitlines()[-1][:300])
    return r.stdout


def _baixar(destino: Path, urls: list[str]) -> list[Path]:
    """Baixa e devolve na ordem da página (o nome do arquivo é um código, não serve para ordenar)."""
    if not urls:
        return []
    saida = _visual("baixar", str(destino), *urls)
    return [Path(x) for x in re.findall(r"^OK (.+)$", saida, re.M) if Path(x).suffix.lower() in IMAGENS]


def _abrir_link(rid: int, url: str) -> None:
    tmp = raiz() / "tmp" / str(rid)
    try:
        tmp.mkdir(parents=True, exist_ok=True)
        captura = tmp / "pagina.jpg"
        saida = _visual("ver-site", url, str(captura))
        urls = [x for x in re.findall(r"^https?://\S+$", saida, re.M)][:16]
        pecas = _baixar(tmp / "pecas", urls)
        feitos = _copiar_imagens(rid, pecas)
        if not feitos:
            raise RuntimeError("a página não mostrou as peças (pode pedir login): envie prints delas")
        _mudar(rid, arquivos=feitos, status="pronta", erro="")
    except Exception as e:  # noqa: BLE001
        try:
            _mudar(rid, status="erro", erro=str(e)[:300])
        except KeyError:
            pass                                  # apagada enquanto abria
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def editar(rid: int, campos: dict) -> dict:
    obter(rid)
    c = {}
    if "nota" in campos:
        c["nota"] = " ".join(str(campos["nota"] or "").split())[:600]
    if "titulo" in campos and str(campos["titulo"] or "").strip():
        c["titulo"] = str(campos["titulo"]).strip()[:120]
    if campos.get("tipo") in TIPOS:
        c["tipo"] = campos["tipo"]
    if "cliente_id" in campos:
        cid = int(campos["cliente_id"]) if campos["cliente_id"] else None
        if cid and store.cliente_por_id(cid) is None:
            raise KeyError(f"não existe o cliente {cid}")
        c["cliente_id"] = cid
    return _mudar(rid, **c) if c else obter(rid)


def apagar(rid: int) -> None:
    with _con() as con:
        _garantir(con)
        con.execute("DELETE FROM repertorio WHERE id=?", (int(rid),))
    shutil.rmtree(raiz() / "biblioteca" / str(int(rid)), ignore_errors=True)


# ── busca nos sites (sem gastar o Claude) ───────────────────────────────────
def buscar(tema: str, video: bool = False, esperar: bool = False) -> dict:
    tema = " ".join((tema or "").split())[:120]
    if len(tema) < 3:
        raise ValueError("diga o que procurar (ex.: social media pousada praia)")
    with _TRAVA:
        if _BUSCA["fazendo"]:
            raise ValueError("já estou buscando: espere terminar")
        bid = str(int(time.time() * 1000))
        _BUSCA.update(id=bid, tema=tema, fazendo=True, itens=[], falhas={}, erro="")
    if esperar:
        _buscar(bid, tema, video)
    else:
        threading.Thread(target=_buscar, args=(bid, tema, video), daemon=True, name="ref-busca").start()
    return situacao_busca()


def _buscar(bid: str, tema: str, video: bool) -> None:
    pasta = raiz() / "buscas" / bid
    try:
        for velha in sorted((raiz() / "buscas").glob("*"))[:-3]:      # só as últimas ficam no disco
            shutil.rmtree(velha, ignore_errors=True)
        pasta.mkdir(parents=True, exist_ok=True)
        _visual("referencias", *tema.split(), "--pasta", str(pasta), *(["--video"] if video else []),
                "--fontes", "pinterest,designi,behance,dribbble,designspiration", timeout=600)
        achado = json.loads(next(pasta.glob("referencias-*.json")).read_text(encoding="utf-8"))
        itens = [{"arquivo": p["arquivo"], "fonte": p.get("fonte") or "pinterest", "titulo": p.get("titulo") or "", "link": p.get("link") or ""}
                 for p in achado.get("pinterest") or [] if p.get("arquivo")]
        links = {c["fonte"]: c["url"] for c in achado.get("capturas") or []}
        for fonte in ("behance", "dribbble", "designspiration"):
            urls = (achado.get("imagens") or {}).get(fonte) or []
            if urls:
                itens += [{"arquivo": str(f), "fonte": fonte, "titulo": "", "link": links.get(fonte, "")}
                          for f in _baixar(pasta / fonte, urls[:12])]
        with _TRAVA:
            _BUSCA.update(itens=itens, falhas=achado.get("falhas") or {},
                          erro="" if itens else "nenhum site devolveu resultado: tente outras palavras")
    except Exception as e:  # noqa: BLE001
        with _TRAVA:
            _BUSCA.update(erro=f"a busca falhou: {str(e)[:200]}")
    finally:
        with _TRAVA:
            _BUSCA["fazendo"] = False


def situacao_busca() -> dict:
    with _TRAVA:
        return {**{k: _BUSCA[k] for k in ("id", "tema", "fazendo", "erro")}, "falhas": sorted(_BUSCA["falhas"]),
                "itens": [{"i": i, **{k: x[k] for k in ("fonte", "titulo", "link")}} for i, x in enumerate(_BUSCA["itens"])]}


def guardar_da_busca(bid: str, indices: list, cliente_id=None, tipo: str = "post", nota: str = "") -> dict:
    """As escolhidas da busca viram UMA referência (o conjunto que o dono gostou)."""
    with _TRAVA:
        if bid != _BUSCA["id"]:
            raise ValueError("essa busca já foi trocada por outra: busque de novo")
        itens = [_BUSCA["itens"][int(i)] for i in dict.fromkeys(indices) if 0 <= int(i) < len(_BUSCA["itens"])]
        tema = _BUSCA["tema"]
    if not itens:
        raise ValueError("escolha pelo menos uma imagem")
    rid = _criar(cliente_id, tipo, tema, next((x["link"] for x in itens if x["link"]), ""), nota)
    feitos = _copiar_imagens(rid, [Path(x["arquivo"]) for x in itens])
    if not feitos:
        apagar(rid)
        raise ValueError("as imagens escolhidas são pequenas demais: escolha outras")
    return _mudar(rid, arquivos=feitos)


def arquivo_da_busca(bid: str, i: int) -> Path:
    with _TRAVA:
        if bid != _BUSCA["id"] or not 0 <= i < len(_BUSCA["itens"]):
            raise KeyError("imagem não encontrada")
        return Path(_BUSCA["itens"][i]["arquivo"])


def arquivo(rid: int, i: int) -> Path:
    arqs = obter(rid)["arquivos"]
    if not 0 <= i < len(arqs):
        raise KeyError("imagem não encontrada")
    return Path(arqs[i])


# ── assinatura: a receita de cada peça ──────────────────────────────────────
def _norm(t: str) -> str:
    import unicodedata
    return unicodedata.normalize("NFKD", t.lower()).encode("ascii", "ignore").decode()


def ler_assinatura(pasta: Path) -> dict:
    """A linha "Assinatura: composição=...; título=...; ..." do fontes/direcao.md."""
    try:
        texto = (Path(pasta) / "fontes" / "direcao.md").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    m = re.search(r"(?im)^[\s>#*\-]*assinatura[\s*]*:[\s*]*(.+)$", texto)
    if not m:
        return {}
    out = {}
    for parte in m.group(1).split(";"):
        k, _, v = parte.partition("=")
        campo = next((c for c in CAMPOS if _norm(c) == _norm(k).strip(" *`")), None)
        if campo and v.strip(" *`."):
            out[campo] = v.strip(" *`.")[:120]
    return out


_VAZIAS = {"de", "da", "do", "das", "dos", "com", "em", "no", "na", "e", "a", "o", "um", "uma", "por", "para", "sobre", "ao"}


def _palavras(t: str) -> set[str]:
    return {p[:6] for p in re.findall(r"[a-z0-9]+", _norm(t)) if p not in _VAZIAS and len(p) > 1}


def iguais(a: dict, b: dict) -> list[str]:
    """Os campos em que as duas peças fazem a mesma coisa."""
    out = []
    for c in CAMPOS:
        x, y = _palavras(a.get(c, "")), _palavras(b.get(c, ""))
        if x and y and len(x & y) / min(len(x), len(y)) >= 0.6:
            out.append(c)
    return out


def _anteriores(t: dict, n: int = 8) -> list[dict]:
    """As últimas receitas do cliente. As do mesmo projeto não contam: uma série TEM que combinar."""
    with _con() as con:
        _garantir(con)
        rows = con.execute("SELECT * FROM assinaturas WHERE trabalho_id<>? AND dados<>'{}' AND "
                           + ("cliente_id=?" if t.get("cliente_id") else "cliente_id IS ?")
                           + " AND (projeto_id IS NULL OR ? IS NULL OR projeto_id<>?) ORDER BY criado_em DESC LIMIT ?",
                           (t["id"], t.get("cliente_id"), t.get("projeto_id"), t.get("projeto_id"), n)).fetchall()
    return [{**dict(r), "dados": json.loads(r["dados"])} for r in rows]


_CONTINUACAO = re.compile(r"mesm[oa]s?\s+(padr|model|layout|estilo|identidade|linha|arte|s[ée]rie)|\bigual\b|continua[çr]|segu(e|ir) o (padr|model)|"
                          r"\btemplate\b|adapta[çr]|redimension|desdobr", re.I)


def quer_continuidade(pedido: str) -> bool:
    return bool(_CONTINUACAO.search(pedido or ""))


def problemas_de_novidade(t: dict, pasta: Path) -> list[str]:
    """Repetiu a receita? (vazio = trouxe algo novo, ou o pedido era para manter)."""
    if quer_continuidade(t.get("pedido", "")) or t.get("revisao_de"):
        return []
    atual = ler_assinatura(pasta)
    if len(atual) < 4:
        return ["novidade: falta a linha `Assinatura: composição=...; título=...; fundo=...; recurso=...; cor=...` em "
                "fontes/direcao.md descrevendo a peça como ela ficou"]
    for ant in _anteriores(t, 3):
        rep = iguais(atual, ant["dados"])
        if len(rep) >= 3:
            return [f"novidade: a peça repete a receita de \"{ant['titulo'] or ant['trabalho_id']}\" ({', '.join(rep)}): mude pelo "
                    "menos 3 dos 5 itens (composição, título, fundo, recurso, cor de apoio), mantendo a marca"]
    return []


def registrar(t: dict, pasta: Path) -> None:
    """Guarda a receita da versão entregue (a revisão atualiza a do trabalho dela)."""
    dados = ler_assinatura(pasta)
    if not dados:
        return
    with _con() as con:
        _garantir(con)
        con.execute("INSERT OR IGNORE INTO assinaturas(trabalho_id, criado_em) VALUES(?,?)", (t["id"], time.time()))
        con.execute("UPDATE assinaturas SET cliente_id=?, projeto_id=?, agente=?, titulo=?, dados=? WHERE trabalho_id=?",
                    (t.get("cliente_id"), t.get("projeto_id"), t.get("agente", ""), str(t.get("titulo") or t.get("pedido") or "")[:80],
                     json.dumps(dados, ensure_ascii=False), t["id"]))
        if t.get("revisao_de"):                   # a revisão substitui a versão anterior, não é outra peça
            con.execute("UPDATE assinaturas SET dados='{}' WHERE trabalho_id=?", (t["revisao_de"],))


def historico(cliente_id: int | None, n: int = 12) -> list[dict]:
    with _con() as con:
        _garantir(con)
        rows = con.execute("SELECT * FROM assinaturas WHERE dados<>'{}'" + (" AND cliente_id=?" if cliente_id else "")
                           + " ORDER BY criado_em DESC LIMIT ?", ((int(cliente_id), n) if cliente_id else (n,))).fetchall()
    return [{**{k: r[k] for k in ("trabalho_id", "criado_em", "agente", "titulo", "desafio")}, "dados": json.loads(r["dados"])}
            for r in rows]


def _desafio(t: dict, tipo: str) -> str:
    """A técnica menos usada (e há mais tempo) por este cliente; o mesmo projeto usa a mesma."""
    lista = DESAFIOS.get(tipo) or ()
    if not lista:
        return ""
    with _con() as con:
        _garantir(con)
        r = con.execute("SELECT desafio FROM assinaturas WHERE trabalho_id=?", (t["id"],)).fetchone()
        if r and r["desafio"]:
            return r["desafio"]
        if t.get("projeto_id"):
            r = con.execute("SELECT desafio FROM assinaturas WHERE projeto_id=? AND desafio<>''", (t["projeto_id"],)).fetchall()
            for x in r:
                if x["desafio"] in lista:
                    return x["desafio"]
        usados = {x["desafio"]: (x["n"], x["u"]) for x in con.execute(
            "SELECT desafio, COUNT(*) n, MAX(criado_em) u FROM assinaturas WHERE "
            + ("cliente_id=?" if t.get("cliente_id") else "cliente_id IS ?") + " GROUP BY desafio", (t.get("cliente_id"),))}
        geral = {x["desafio"]: x["n"] for x in con.execute("SELECT desafio, COUNT(*) n FROM assinaturas GROUP BY desafio")}
    return min(lista, key=lambda d: (*usados.get(d, (0, 0)), geral.get(d, 0), lista.index(d)))


# ── entra no trabalho ───────────────────────────────────────────────────────
def preparar(t: dict, pasta: Path) -> str:
    """Copia as referências da vez para a pasta do trabalho e devolve o trecho do CLAUDE.md."""
    tipo = _TIPO_DO_AGENTE.get(t.get("agente", ""))
    if not tipo:
        return ""
    with _con() as con:
        _garantir(con)
        feito = con.execute("SELECT desafio, referencias FROM assinaturas WHERE trabalho_id=?", (t["id"],)).fetchone()
    todas = [r for r in listar(t.get("cliente_id")) if r["status"] == "pronta" and r["arquivos"]
             and (t.get("cliente_id") or r["cliente_id"] is None)]
    if feito:                                     # o trabalho continuou: as mesmas de antes
        ids = json.loads(feito["referencias"] or "[]")
        refs = [r for r in todas if r["id"] in ids]
    else:
        doTipo = [r for r in todas if r["tipo"] == tipo]
        ordem = sorted(doTipo, key=lambda r: (r["usos"], r["cliente_id"] is None, -r["id"]))
        refs = ordem[:3]
    continuar = quer_continuidade(t.get("pedido", ""))
    # em post e anúncio a técnica sorteada só trazia peça esquisita: lá quem manda é a referência
    desafio = "" if continuar or tipo == "post" or tipo not in DESAFIOS else _desafio(t, tipo)
    if not feito:
        with _con() as con:
            _garantir(con)
            con.execute("INSERT OR IGNORE INTO assinaturas(trabalho_id, criado_em, cliente_id, projeto_id, agente, titulo, desafio, referencias) "
                        "VALUES(?,?,?,?,?,?,?,?)", (t["id"], time.time(), t.get("cliente_id"), t.get("projeto_id"), t.get("agente", ""),
                                                    str(t.get("titulo") or "")[:80], desafio, json.dumps([r["id"] for r in refs])))
            for r in refs:
                con.execute("UPDATE repertorio SET usos=usos+1, ultimo_uso=? WHERE id=?", (time.time(), r["id"]))
    linhas = []
    destino = Path(pasta) / "fontes" / "referencias"
    copiadas = []
    for r in refs:
        nomes = []
        for k, a in enumerate(r["arquivos"][:4], 1):
            alvo = destino / "dono" / f"{r['id']}-{k:02d}.jpg"
            alvo.parent.mkdir(parents=True, exist_ok=True)
            if not alvo.is_file():
                shutil.copy2(a, alvo)
            nomes.append(alvo.name)
            copiadas.append(alvo)
        linhas.append(f"- {', '.join(nomes)}: {r['titulo'] or 'referência'}" + (f". O que o dono gostou: {r['nota']}" if r["nota"] else "")
                      + (f" ({r['link']})" if r["link"] else ""))
    out = ["", "## Repertório: variar o layout sem sair do assunto"]
    if copiadas:
        try:
            from haizen.producao import visual
            import contextlib
            import io
            with contextlib.redirect_stdout(io.StringIO()):
                visual.prancha(SimpleNamespace(imagens=[str(c) for c in copiadas], saida=str(destino / "prancha-do-dono.jpg"),
                                               colunas=4, largura=1800, legendas=True))
        except Exception as e:  # noqa: BLE001 - a prancha ajuda, os arquivos já estão lá
            print(f"[HAIZEN] prancha do repertório: {e}")
        out += ["REFERÊNCIAS ESCOLHIDAS PELO DONO (são a principal; já estão em `fontes/referencias/dono/`, com a grade em "
                "`fontes/referencias/prancha-do-dono.jpg`). Abra, decupe e alcance o mesmo nível, sem copiar layout, texto, foto ou marca. Se o pedido também trouxe referências, elas vêm antes destas: refaça a "
                "prancha juntando as duas, sem apagar estas:",
                *linhas]
    ant = [] if continuar else _anteriores(t)
    if continuar:
        out.append("O pedido é de CONTINUIDADE: mantenha o sistema da peça anterior; a novidade fica no acabamento.")
    if ant:
        out += ["O QUE ESTE CLIENTE JÁ RECEBEU (não repita a receita):",
                *[f"- {a['titulo'] or a['trabalho_id']}: " + "; ".join(f"{k}={v}" for k, v in a["dados"].items()) for a in ant]]
    if desafio:
        out.append(f"SUGESTÃO PARA VARIAR (opcional): {desafio}. Só use se deixar o pedido MAIS claro; na dúvida, ignore e faça o simples bem feito.")
    if not continuar:
        out.append("A MARCA continua (logo, cores, tom, regras do cliente); o que muda é a solução: pelo menos 3 destes 5 itens têm que ser "
                   "diferentes das 3 últimas peças. Peças da MESMA série combinam entre si.")
    out.append("Em `fontes/direcao.md`, logo depois da linha `Linguagem:`, descreva a peça como ela ficou, em poucas palavras por item: "
               "`Assinatura: composição=...; título=...; fundo=...; recurso=...; cor=...` (o código compara com as anteriores).")
    return "\n".join(out) + "\n"

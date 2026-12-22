"""Ao vivo: a peça nascendo, na tela, enquanto o agente trabalha.

Nada muda em como o agente roda e nada gasta Claude. São duas fontes, só de leitura:

- a CONVERSA que o Claude Code grava em ~/.claude/projects/<pasta>/<sessão>.jsonl a cada passo: vira
  frases curtas ("Renderizando a peça"), o plano dele e o que ele escreveu;
- a PASTA do trabalho: cada imagem ou vídeo que aparece ou muda vira um quadro guardado (o agente grava
  por cima do mesmo arquivo; aqui fica a sequência de versões).

Entre um render e outro, se alguém está com a tela aberta, o HTML em construção também é fotografado.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from haizen import recados, store

IMAGENS = {".png", ".jpg", ".jpeg", ".webp"}
VIDEOS = {".mp4", ".mov", ".webm"}
INTERVALO = 2.0
MAX_QUADROS, MAX_REFS, MAX_ARQUIVOS = 240, 30, 3000
GUARDAR = 40                                  # quantos trabalhos ficam com a sequência no disco
_FORA = {"node_modules", "__pycache__", "00 - Material enviado", "marca", "kit", "aprovados", "skills"}
_TRAVA = threading.RLock()
_TRAB: dict[int, dict] = {}                   # estado em memória de cada trabalho visto
_OLHANDO: dict[int, float] = {}


def raiz() -> Path:
    from core.data_paths import data_dir
    d = Path(data_dir()) / "aovivo"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _estado(tid: int) -> dict:
    with _TRAVA:
        e = _TRAB.get(tid)
        if e is None:
            e = {"quadros": [], "inicio": 0.0, "passos": [], "plano": []}
            with contextlib.suppress(OSError, ValueError):
                e.update(json.loads((raiz() / str(tid) / "aovivo.json").read_text(encoding="utf-8")))
            e.update(arquivos={}, lidos={}, tarefas=[], abertos={}, html={})
            if len(_TRAB) > 30:
                for velho in [k for k in _TRAB if k != tid and not _TRAB[k].get("rodando")][:10]:
                    _TRAB.pop(velho, None)
            _TRAB[tid] = e
        return e


def _salvar(tid: int, e: dict) -> None:
    d = raiz() / str(tid)
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / "aovivo.tmp"
    tmp.write_text(json.dumps({k: e[k] for k in ("quadros", "inicio", "passos", "plano")}, ensure_ascii=False), encoding="utf-8")
    tmp.replace(d / "aovivo.json")


# ── a conversa do agente → frases ───────────────────────────────────────────
_FERRAMENTAS = {
    "render": "Renderizando a peça", "animar": "Animando o vídeo quadro a quadro", "referencias": "Procurando referências",
    "ver_site": "Abrindo um site de referência", "baixar_imagens": "Baixando as imagens de referência", "prancha": "Montando a prancha para comparar",
    "recortar": "Recortando a foto", "tratar_foto": "Tratando a foto", "gerar_imagem": "Gerando uma imagem", "buscar_fotos": "Procurando fotos",
    "video": "Montando o vídeo", "narrar": "Gravando a narração", "legendar": "Colocando legenda", "mixar": "Misturando o áudio",
    "quadros": "Conferindo os quadros do vídeo", "folha_de_contato": "Conferindo o vídeo", "remotion_quadro": "Conferindo um quadro do vídeo",
    "remotion_render": "Exportando o vídeo", "hyperframes_quadros": "Conferindo as cenas do vídeo", "hyperframes_render": "Exportando o vídeo",
    "hyperframes_checar": "Checando o vídeo", "decupar_referencia": "Estudando o vídeo de referência", "baixar_video": "Baixando o vídeo de referência",
    "inventario": "Vendo o material do cliente", "cores": "Tirando as cores da marca", "kit_de_design": "Escolhendo as bases de design",
    "trilhas": "Escolhendo a trilha", "vozes": "Escolhendo a voz", "ffmpeg": "Editando o vídeo", "python": "Rodando um script",
}


def _frase(nome: str, ent: dict) -> str:
    ent = ent if isinstance(ent, dict) else {}
    arq = Path(str(ent.get("file_path") or ent.get("path") or "").replace("\\", "/"))
    ext = arq.suffix.lower()
    if nome.startswith("mcp__"):
        curto = nome.rsplit("__", 1)[-1]
        frase = _FERRAMENTAS.get(curto) or ("Usando o Canva" if curto.startswith("canva") else "Usando " + curto.replace("_", " "))
        alvo = ent.get("saida") or ent.get("tema") or ent.get("busca") or ""
        return f"{frase}: {Path(str(alvo)).name if ent.get('saida') else str(alvo)[:80]}" if alvo else frase
    if nome == "Read":
        return (f"Olhando {arq.name}" if ext in IMAGENS else f"Lendo {arq.name}") if arq.name else "Lendo o material"
    if nome in ("Write", "Edit", "MultiEdit"):
        if arq.name == "direcao.md":
            return "Definindo o conceito"
        return ("Escrevendo " if nome == "Write" else "Ajustando ") + (arq.name or "um arquivo")
    if nome in ("Bash", "PowerShell"):
        return str(ent.get("description") or "")[:110] or "Rodando um comando"
    if nome == "WebSearch":
        return f"Pesquisando: {str(ent.get('query') or '')[:80]}"
    if nome == "WebFetch":
        return "Abrindo uma página"
    if nome == "Skill":
        return f"Usando a skill {str(ent.get('skill') or ent.get('command') or '')[:50]}"
    return "Procurando nos arquivos" if nome in ("Glob", "Grep", "LS") else ""


def _pastas_da_conversa(pasta: Path) -> list[tuple[Path, str]]:
    base = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
    out = []
    for p, quem in ((pasta, "agente"), (pasta / "fontes", "diretor")):      # a checagem de qualidade roda em fontes/
        nome = re.sub(r"[^a-zA-Z0-9]", "-", str(p.resolve()))
        d = base / nome
        if not d.is_dir() and len(nome) > 200:                              # nome longo: o Claude Code corta e põe um código
            d = next((x for x in base.glob(nome[:200] + "*") if x.is_dir()), d)
        if d.is_dir():
            out.append((d, quem))
    return out


def _quando(d: dict) -> float:
    try:
        return datetime.fromisoformat(str(d.get("timestamp")).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return time.time()


def _ler_conversa(e: dict, pasta: Path) -> None:
    """Lê só o que chegou desde a última vez."""
    novos = []
    for d, quem in _pastas_da_conversa(pasta):
        for arq in d.glob("*.jsonl"):
            try:
                st = arq.stat()
                if st.st_mtime < e["inicio"] - 5:
                    continue
                pos = e["lidos"].get(str(arq), 0)
                if st.st_size <= pos:
                    continue
                with open(arq, "rb") as f:
                    f.seek(pos)
                    bruto = f.read()
            except OSError:
                continue
            fim = bruto.rfind(b"\n") + 1                                     # a última linha pode estar pela metade
            e["lidos"][str(arq)] = pos + fim
            for linha in bruto[:fim].splitlines():
                with contextlib.suppress(ValueError, AttributeError, TypeError):
                    novos += _passos_da_linha(e, json.loads(linha), quem)
    novos = [p for p in novos if p["q"] >= e["inicio"] - 5]                  # conversa retomada traz o passado junto
    if novos:
        e["passos"] = sorted(e["passos"] + novos, key=lambda p: p["q"])[-400:]


def _passos_da_linha(e: dict, d: dict, quem: str) -> list[dict]:
    conteudo = (d.get("message") or {}).get("content")
    if d.get("isSidechain") or not isinstance(conteudo, list):
        return []
    q, out = _quando(d), []
    for c in conteudo:
        tipo = c.get("type")
        if tipo == "tool_result":
            e["abertos"].pop(c.get("tool_use_id"), None)
        elif tipo == "text" and d.get("type") == "assistant" and (c.get("text") or "").strip():
            if quem == "agente":                                             # o do diretor é um JSON com a nota
                out.append({"q": q, "t": "fala", "quem": quem, "texto": c["text"].strip()[:600]})
        elif tipo == "tool_use":
            nome, ent = c.get("name") or "", c.get("input") or {}
            if nome == "TodoWrite":
                e["plano"] = [{"texto": str(x.get("content") or "")[:140], "s": x.get("status") or "pending"}
                              for x in ent.get("todos") or []][:30]
                continue
            if nome == "TaskCreate":
                e["tarefas"].append({"texto": str(ent.get("subject") or "")[:140], "s": "pending"})
                e["plano"] = e["tarefas"][:30]
                continue
            if nome == "TaskUpdate":
                i = int(ent.get("taskId") or 0) - 1
                if 0 <= i < len(e["tarefas"]) and ent.get("status"):
                    e["tarefas"][i]["s"] = ent["status"]
                continue
            frase = _frase(nome, ent)
            if frase:
                e["abertos"][c.get("id")] = q
                out.append({"q": q, "t": "passo", "quem": quem, "texto": frase, "id": c.get("id")})
    return out


def anotar(tid: int, texto: str) -> None:
    """Um passo do próprio Atlas (antes de o agente começar). Texto vazio encerra o último."""
    with _TRAVA:
        e = _estado(int(tid))
        for k in [k for k in e["abertos"] if str(k).startswith("atlas-")]:
            e["abertos"].pop(k)
        if texto:
            ident = f"atlas-{len(e['passos'])}-{time.time()}"
            e["abertos"][ident] = time.time()
            e["passos"].append({"q": time.time(), "t": "passo", "quem": "atlas", "texto": texto[:200], "id": ident})


# ── a pasta → quadros ───────────────────────────────────────────────────────
def _papel(rel: str) -> str:
    r = rel.lower()
    if "quadros-qa" in r or "kit-da-marca" in r:
        return ""                             # as folhas do diretor repetem a peça; o kit não é produção
    if any(x in r for x in ("referencias", "pinterest", "decupagem", "historico-do-cliente")):
        return "referencia"
    if any(x in r for x in ("fontes/fotos", "fontes/videos", "fontes/logo", "fontes/fonts")):
        return "material"
    return "previa" if r.startswith("fontes/") else "peca"


def _miniatura(origem: Path, destino: Path) -> str:
    """JPG leve do quadro; devolve o código da imagem, para não repetir quadro igual."""
    from PIL import Image
    with Image.open(origem) as im:
        im.draft("RGB", (1400, 1400))
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            fundo = Image.new("RGBA", im.size, (238, 240, 239, 255))
            fundo.alpha_composite(im)
            im = fundo
        im = im.convert("RGB")
        if min(im.size) < 60:
            return ""
        im.thumbnail((1200, 2400))
        im.save(destino, "JPEG", quality=84)
        return hashlib.md5(im.tobytes()).hexdigest()


def _guardar(tid: int, e: dict, origem: Path, rel: str, tipo: str, papel: str) -> bool:
    d = raiz() / str(tid)
    d.mkdir(parents=True, exist_ok=True)
    n = (e["quadros"][-1]["n"] + 1) if e["quadros"] else 1
    alvo = d / f"{n}.jpg"
    try:
        if tipo == "video":
            from haizen.producao.ferramentas import _ffmpeg_achado
            exe = _ffmpeg_achado()
            if not exe:
                return False
            tmp = d / "quadro.png"
            for seg in ("1", "0"):
                subprocess.run([exe, "-y", "-loglevel", "error", "-ss", seg, "-i", str(origem), "-frames:v", "1", "-vf", "scale='min(1080,iw)':-2",
                                str(tmp)], stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
                if tmp.is_file():
                    break
            cod = _miniatura(tmp, alvo) + str(origem.stat().st_size)
            tmp.unlink(missing_ok=True)
        else:
            cod = _miniatura(origem, alvo)
    except Exception:  # noqa: BLE001 - arquivo pela metade: a próxima olhada pega
        alvo.unlink(missing_ok=True)
        return False
    if not cod or any(x["cod"] == cod for x in e["quadros"][-60:]):
        alvo.unlink(missing_ok=True)
        return True
    with _TRAVA:
        versao = 1 + sum(1 for x in e["quadros"] if x["nome"] == rel and x["tipo"] == tipo)
        e["quadros"].append({"n": n, "q": time.time(), "nome": rel, "tipo": tipo, "papel": papel, "versao": versao, "cod": cod})
        sobra = [x for x in e["quadros"] if x["papel"] == "referencia"][:-MAX_REFS]
        sobra += [x for x in e["quadros"] if x not in sobra][:-MAX_QUADROS]
        for x in sobra:
            e["quadros"].remove(x)
            (d / f"{x['n']}.jpg").unlink(missing_ok=True)
    return True


def olhar(tid: int, pasta: Path) -> None:
    """Uma passada na pasta: o que apareceu ou mudou (e já parou de ser gravado) vira quadro."""
    e = _estado(tid)
    mudou, vistos = [], 0
    for r, dirs, arqs in os.walk(pasta):
        dirs[:] = [d for d in dirs if d not in _FORA and not d.startswith(".")]
        for a in arqs:
            vistos += 1
            f = Path(r) / a
            ext = f.suffix.lower()
            if ext not in IMAGENS and ext not in VIDEOS and ext != ".html":
                continue
            try:
                st = f.stat()
            except OSError:
                continue
            if st.st_mtime < e["inicio"] - 3 or not st.st_size:
                continue                      # já estava lá (material, versão anterior)
            rel, marca = f.relative_to(pasta).as_posix(), (st.st_mtime_ns, st.st_size)
            antes = e["arquivos"].get(rel)
            if antes == (marca, True):
                continue
            if antes is None or antes[0] != marca:
                e["arquivos"][rel] = (marca, False)      # mudou agora: espera assentar
                continue
            if ext in VIDEOS and time.time() - st.st_mtime < 4:
                continue
            mudou.append((st.st_mtime, f, rel, ext, marca))
        if vistos > MAX_ARQUIVOS:
            break
    novo = False
    for _m, f, rel, ext, marca in sorted(mudou):
        papel = _papel(rel)
        if ext == ".html":
            if papel not in ("referencia", "material", ""):
                e["html"][rel] = f
        elif papel and not (papel == "material" and ext in VIDEOS):
            if not _guardar(tid, e, f, rel, "video" if ext in VIDEOS else "imagem", papel) and time.time() - _m < 60:
                continue
            novo = True
        e["arquivos"][rel] = (marca, True)
    if novo:
        _salvar(tid, e)


def _tamanho(html: str) -> tuple[int, int]:
    for regra in re.findall(r"\{([^{}]*)\}", html[:200_000]):
        w = re.search(r"(?<![\w-])width\s*:\s*(\d{3,4})px", regra)
        h = re.search(r"(?<![\w-])height\s*:\s*(\d{3,4})px", regra)
        if w and h and int(w[1]) >= 600 and int(h[1]) >= 500:
            return min(int(w[1]), 2400), min(int(h[1]), 3000)
    return 1440, 1800


def fotografar_html(tid: int, pasta: Path) -> None:
    """O HTML ainda sem render vira um rascunho na tela (só enquanto alguém está olhando)."""
    e = _estado(tid)
    if not e["html"] or time.time() - _OLHANDO.get(tid, 0) > 20 or time.time() - e.get("html_em", 0) < 12:
        return
    rel, f = e["html"].popitem()
    e["html"].clear()
    if any(x["tipo"] != "rascunho" and x["papel"] in ("peca", "previa") and x["q"] >= f.stat().st_mtime for x in e["quadros"]):
        return                                # já saiu o render dele: o rascunho só atrapalharia
    e["html_em"] = time.time()
    tmp = raiz() / str(tid) / "rascunho.png"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    try:
        larg, alt = _tamanho(f.read_text(encoding="utf-8", errors="replace"))
        from haizen.producao import ferramentas
        env = {k: v for k, v in os.environ.items() if not re.search(r"KEY|TOKEN|SECRET|SENHA|PASSWORD|CHAVE", k, re.I)}
        subprocess.run([sys.executable, str(Path(ferramentas.__file__)), "render", str(f), str(tmp), "--largura", str(larg), "--altura", str(alt)],
                       stdin=subprocess.DEVNULL, capture_output=True, timeout=90, env=env,
                       **({} if os.name == "nt" else {"preexec_fn": lambda: os.nice(10)}))
        if tmp.is_file() and _guardar(tid, e, tmp, rel, "rascunho", "previa"):
            _salvar(tid, e)
    except Exception as x:  # noqa: BLE001 - é só uma prévia
        print(f"[HAIZEN] ao vivo, rascunho: {x}")
    finally:
        tmp.unlink(missing_ok=True)


# ── acompanha um trabalho enquanto ele roda ─────────────────────────────────
@contextlib.contextmanager
def acompanhar(t: dict):
    """Usado pelo executor em volta do trabalho. Nunca atrapalha a entrega."""
    parar, fio, tid = threading.Event(), None, int(t["id"])
    try:
        e = _estado(tid)
        e["inicio"] = e["inicio"] or time.time()       # retomado: continua a mesma sequência
        e["rodando"] = True
        _limpar(tid)
        fio = threading.Thread(target=_vigiar, args=(tid, parar), daemon=True, name=f"aovivo-{tid}")
        fio.start()
    except Exception as x:  # noqa: BLE001
        print(f"[HAIZEN] ao vivo: {x}")
    try:
        yield
    finally:
        parar.set()
        if fio:
            fio.join(20)
        with contextlib.suppress(Exception):
            _estado(tid)["rodando"] = False


def _pasta_de(tid: int) -> Path | None:
    p = (store.trabalho(tid) or {}).get("pasta")
    return Path(p) if p and Path(p).is_dir() else None


def _vigiar(tid: int, parar: threading.Event) -> None:
    while True:
        ultima = parar.wait(INTERVALO)
        try:
            pasta = _pasta_de(tid)
            if pasta:
                for _ in range(2 if ultima else 1):    # na saída, a 2ª passada pega o que acabou de ser gravado
                    olhar(tid, pasta)
                if not ultima:
                    fotografar_html(tid, pasta)
                else:
                    with _TRAVA:
                        _ler_conversa(_estado(tid), pasta)
                        _salvar(tid, _estado(tid))
        except Exception as x:  # noqa: BLE001
            print(f"[HAIZEN] ao vivo: {x}")
        if ultima:
            return


def _limpar(atual: int) -> None:
    pastas = sorted((p for p in raiz().iterdir() if p.is_dir() and p.name.isdigit() and int(p.name) != atual),
                    key=lambda p: p.stat().st_mtime, reverse=True)
    for p in pastas[GUARDAR:]:
        shutil.rmtree(p, ignore_errors=True)


# ── para a tela ─────────────────────────────────────────────────────────────
def _cartao(t: dict) -> dict:
    c = store.cliente_por_id(t["cliente_id"]) if t.get("cliente_id") else None
    return {"id": t["id"], "titulo": t.get("titulo") or (t.get("pedido") or "")[:70], "agente": t["agente"], "status": t["status"],
            "cliente": (c or {}).get("nome") or ""}


def listar() -> dict:
    """Quem está rodando agora, quem vem depois e os últimos com sequência guardada."""
    recentes = store.listar_trabalhos(None, 120)
    guardados = {int(p.name) for p in raiz().iterdir() if p.is_dir() and p.name.isdigit()}
    rodando = [t for t in recentes if t["status"] == "executando"]
    return {"rodando": [_cartao(t) for t in rodando],
            "fila": sum(1 for t in recentes if t["status"] == "na_fila"),
            "anteriores": [_cartao(t) for t in recentes if t["id"] in guardados and t["status"] != "executando"][:20]}


def _texto_em_construcao(pasta: Path, inicio: float) -> dict | None:
    """O documento que o agente está escrevendo (textos, roteiros, propostas)."""
    melhor = None
    for f in [*pasta.glob("*.md"), *pasta.glob("*.txt"), *(pasta / "fontes").glob("*.md"), *(pasta / "fontes").glob("*.txt")]:
        with contextlib.suppress(OSError):
            m = f.stat().st_mtime
            if f.name not in ("CLAUDE.md", "RELATORIO.md", ".trabalho") and m >= inicio - 3 and (melhor is None or m > melhor[0]):
                melhor = (m, f)
    if not melhor:
        return None
    with contextlib.suppress(OSError):
        return {"nome": melhor[1].relative_to(pasta).as_posix(), "q": melhor[0],
                "conteudo": melhor[1].read_text(encoding="utf-8", errors="replace")[:6000]}
    return None


def _parado(t: dict) -> dict | None:
    from haizen import worker
    return worker.motivo_parado(t)


def ver(tid: int) -> dict:
    t = store.trabalho(int(tid))
    if t is None:
        raise KeyError("trabalho não encontrado")
    tid, rodando = int(tid), t["status"] == "executando"
    pasta, e, texto = _pasta_de(tid), _estado(tid), None
    if rodando:
        _OLHANDO[tid] = time.time()
    with _TRAVA:
        if pasta and e["inicio"]:
            if rodando:
                _ler_conversa(e, pasta)
            texto = _texto_em_construcao(pasta, e["inicio"])
        passos = e["passos"][-80:]
        agora = None
        if rodando:
            aberto = [p for p in passos if p.get("id") in e["abertos"]]
            ult = aberto[-1] if aberto else None
            if ult:
                agora = {"texto": ult["texto"], "q": ult["q"], "quem": ult["quem"]}
            else:
                agora = {"texto": "Pensando no próximo passo" if passos else "Lendo o pedido",
                         "q": passos[-1]["q"] if passos else e["inicio"] or time.time(), "quem": passos[-1]["quem"] if passos else "agente"}
        return {**_cartao(t), "pedido": (t.get("pedido") or "")[:600], "rodando": rodando, "parado": _parado(t), "inicio": e["inicio"], "hora": time.time(),
                "agora": agora, "plano": e["plano"], "passos": [{k: p[k] for k in ("q", "t", "quem", "texto")} for p in passos],
                "quadros": [{k: x[k] for k in ("n", "q", "nome", "tipo", "papel", "versao")} for x in e["quadros"]], "texto": texto, "recados": recados.listar(tid),
                "aceita_recado": rodando and t["agente"] != "gerente" and t.get("executor") == "claude"}


def quadro(tid: int, n: int) -> Path:
    f = raiz() / str(int(tid)) / f"{int(n)}.jpg"
    if not f.is_file():
        raise KeyError("quadro não encontrado")
    return f

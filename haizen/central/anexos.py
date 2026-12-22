"""Arquivos que você envia ao Atlas e aos projetos (fotos, vídeos, PDFs, logos).

Cada envio fica em %LOCALAPPDATA%\\JarvisGPT\\jarvis-claude\\anexos com um id
(o nome salvo). O Claude abre de lá; ao abrir um projeto, os arquivos são
copiados para a pasta do projeto, em "00 - Material enviado".
"""
from __future__ import annotations

import json
import glob as _glob
import re
import shutil
import time
from pathlib import Path

LIMITE = 300_000_000            # 300 MB num envio único (arquivos pequenos)
LIMITE_PARTES = 2_000_000_000   # 2 GB em pedaços (vídeos de celular)
PEDACO_MAX = 16 * 1024 * 1024   # cada pedaço do envio em partes
TIPOS = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
         ".webp": "image/webp", ".heic": "image/heic", ".svg": "image/svg+xml", ".pdf": "application/pdf",
         ".mp4": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm", ".mp3": "audio/mpeg",
         ".m4a": "audio/mp4", ".ogg": "audio/ogg", ".wav": "audio/wav", ".txt": "text/plain; charset=utf-8"}
IMAGENS = {".png", ".jpg", ".jpeg", ".gif", ".webp"}


def pasta() -> Path:
    from core.data_paths import data_dir
    p = Path(data_dir()) / "jarvis-claude" / "anexos"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _nome_seguro(nome: str) -> str:
    nome = Path(str(nome or "").replace("\\", "/")).name
    nome = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", nome)
    nome = " ".join(nome.split()).strip(" .")
    return nome[-120:] or "arquivo"


def salvar(nome: str, dados: bytes) -> dict:
    if not dados:
        raise ValueError("arquivo vazio")
    if len(dados) > LIMITE:
        raise ValueError("arquivo grande demais (máximo 300 MB)")
    original = _nome_seguro(nome)
    aid = f"{time.strftime('%Y%m%d-%H%M%S')}-{int(time.time() * 1000) % 1000:03d}-{original}"
    (pasta() / aid).write_bytes(dados)
    return descrever(aid)


_ID = re.compile(r"(\d{8}-\d{6}-\d{3})-")


def _normal(nome: str) -> str:
    """Forma comparável de um nome: o agente às vezes redigita o nome com outra forma de acento
    (NFD do Mac x NFC), "x" no lugar de "×", traço longo, espaço duplo ou outra caixa."""
    import unicodedata
    n = unicodedata.normalize("NFC", str(nome or "")).casefold()
    for de, para in (("×", "x"), ("–", "-"), ("—", "-"), ("_", " ")):
        n = n.replace(de, para)
    return " ".join(n.replace(" - ", "-").replace(" -", "-").replace("- ", "-").split())


# ── envio em pedaços (celular): cada parte vai para o disco, dá para repetir a que falhou ──
def _parciais() -> Path:
    p = pasta() / ".parciais"
    p.mkdir(exist_ok=True)
    limite = time.time() - 86400                     # restos de envios abandonados há mais de 1 dia
    for f in p.iterdir():
        try:
            if f.stat().st_mtime < limite:
                f.unlink()
        except OSError:
            pass
    return p


def iniciar_envio(nome: str, tamanho: int) -> dict:
    import secrets
    tamanho = int(tamanho or 0)
    if tamanho <= 0:
        raise ValueError("arquivo vazio")
    if tamanho > LIMITE_PARTES:
        raise ValueError(f"arquivo grande demais ({tamanho / 1e9:.1f} GB; máximo 2 GB)")
    token = secrets.token_hex(16)
    (_parciais() / f"{token}.json").write_text(json.dumps({"nome": _nome_seguro(nome), "tamanho": tamanho}), encoding="utf-8")
    (_parciais() / token).touch()
    return {"upload": token, "pedaco": 8 * 1024 * 1024}


def _envio(token: str) -> tuple[Path, dict]:
    if not re.fullmatch(r"[0-9a-f]{32}", str(token or "")):
        raise ValueError("envio inválido")
    arq, meta = _parciais() / token, _parciais() / f"{token}.json"
    if not arq.exists() or not meta.exists():
        raise ValueError("envio expirado: mande o arquivo de novo")
    return arq, json.loads(meta.read_text(encoding="utf-8"))


def gravar_parte(token: str, inicio: int, dados: bytes) -> dict:
    """Grava `dados` na posição `inicio` (repetir a mesma parte é seguro)."""
    arq, meta = _envio(token)
    inicio = int(inicio)
    if inicio < 0 or inicio + len(dados) > meta["tamanho"] or len(dados) > PEDACO_MAX:
        raise ValueError("pedaço fora do tamanho do arquivo")
    with arq.open("r+b") as f:
        f.seek(inicio)
        f.write(dados)
    return {"recebido": arq.stat().st_size}


def concluir_envio(token: str) -> dict:
    arq, meta = _envio(token)
    if arq.stat().st_size != meta["tamanho"]:
        raise ValueError(f"o arquivo chegou incompleto ({arq.stat().st_size} de {meta['tamanho']} bytes): mande de novo")
    aid = f"{time.strftime('%Y%m%d-%H%M%S')}-{int(time.time() * 1000) % 1000:03d}-{meta['nome']}"
    arq.replace(pasta() / aid)
    (_parciais() / f"{token}.json").unlink(missing_ok=True)
    return descrever(aid)


def caminho(aid: str) -> Path:
    """O arquivo de um id, de um caminho na pasta de anexos ou do nome original. Nada fora dela."""
    raiz = pasta().resolve()
    bruto = str(aid or "").strip().strip("[]").removeprefix("anexo:").strip()
    nome = Path(bruto.replace("\\", "/")).name
    p = (Path(bruto) if Path(bruto).is_absolute() else raiz / _nome_seguro(bruto)).resolve()
    if p.parent == raiz and p.is_file():
        return p
    achado = _procurar(raiz, nome)
    if achado is None:
        raise KeyError(f"não achei o arquivo \"{nome_original(nome)}\" entre os que você enviou: mande de novo")
    return achado


def _procurar(raiz: Path, nome: str) -> Path | None:
    # 1. pelo id do envio (data, hora e milésimos no começo: único)
    m = _ID.match(nome)
    if m:
        cand = [f for f in raiz.glob(f"{m.group(1)}-*") if f.is_file()]
        if len(cand) == 1:
            return cand[0].resolve()
        alvo = _normal(nome)
        for f in cand:
            if _normal(f.name) == alvo:
                return f.resolve()
    # 2. pelo nome (com ou sem o id), o envio mais recente primeiro
    alvo = _normal(nome_original(nome))
    if not alvo:
        return None
    for f in sorted((f for f in raiz.iterdir() if f.is_file() and not f.name.startswith(".")), key=lambda f: f.name, reverse=True):
        if _normal(nome_original(f.name)) == alvo:
            return f.resolve()
    return None


def nome_original(aid: str) -> str:
    m = re.match(r"\d{8}-\d{6}-\d{3}-(.*)", Path(aid).name)
    return m.group(1) if m else Path(aid).name


def descrever(aid: str) -> dict:
    p = caminho(aid)
    return {"id": p.name, "nome": nome_original(p.name), "tamanho": p.stat().st_size,
            "imagem": p.suffix.lower() in IMAGENS, "caminho": str(p)}


def varios(ids) -> list[dict]:
    out = []
    for aid in ids or []:
        d = descrever(str(aid))
        if d["id"] not in {x["id"] for x in out}:
            out.append(d)
    return out[-20:]                                     # passou do limite: valem os mais recentes


def tipo(p: Path) -> str:
    return TIPOS.get(p.suffix.lower(), "application/octet-stream")


def copiar_para(ids, destino: Path) -> list[Path]:
    """Copia os anexos para `destino` com o nome original (sem sobrescrever)."""
    destino.mkdir(parents=True, exist_ok=True)
    feitos = []
    for d in varios(ids):
        alvo = destino / d["nome"]
        # prints chegam todos como "image.png": procura também em "image (2).png"... senão cada versão copiava tudo de novo
        if any(f.is_file() and f.stat().st_size == d["tamanho"] for f in [alvo, *destino.glob(f"{_glob.escape(alvo.stem)} (*){_glob.escape(alvo.suffix)}")]):
            continue                                     # já copiado antes
        n = 2
        while alvo.exists():
            alvo = destino / f"{Path(d['nome']).stem} ({n}){Path(d['nome']).suffix}"
            n += 1
        shutil.copy2(d["caminho"], alvo)
        feitos.append(alvo)
    return feitos


def texto_para_o_claude(lista: list[dict]) -> str:
    linhas = [f"- {d['nome']} · id [anexo:{d['id']}] · {d['caminho']}" for d in lista]
    return ("\n\n[Arquivos que o usuário enviou junto com esta mensagem. Abra com a ferramenta Read "
            "(imagens e PDFs você vê). Para usar num projeto, no tráfego ou em outra mensagem depois, passe o "
            "id [anexo:...] COPIADO exatamente (não redigite o nome) em `anexos` do projeto_criar, do "
            "trabalho_refazer ou do trafego_subir_criativos. Eles ficam guardados: valem nas próximas mensagens.]\n"
            + "\n".join(linhas))

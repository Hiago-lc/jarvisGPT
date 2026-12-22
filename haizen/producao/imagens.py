"""Fontes de imagem para os criativos: fotos de banco (Pexels, Unsplash) e geração por IA (Gemini, OpenAI).

O Atlas escolhe sozinho a fonte mais viável no momento: só usa as que têm chave configurada,
pula as que falharam há pouco (sem crédito, limite, chave recusada) e respeita um teto mensal de
imagens por IA. As chaves ficam no ambiente do servidor de produção (nunca no agente nem na pasta
do cliente):

    CLOUDFLARE_ACCOUNT_ID + CLOUDFLARE_API_TOKEN (IA grátis por dia), GEMINI_API_KEY, OPENAI_API_KEY,
    PEXELS_API_KEY, UNSPLASH_ACCESS_KEY, PIXABAY_API_KEY

Opcionais: GEMINI_MODELO_IMAGEM, OPENAI_MODELO_IMAGEM, CLOUDFLARE_MODELO_IMAGEM, HAIZEN_IMAGENS_ORDEM
("cloudflare,gemini,openai"), HAIZEN_IMAGENS_IA_MES (teto mensal das IAs PAGAS, padrão 150).
"""
from __future__ import annotations

import base64
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent"
OPENAI_URL = "https://api.openai.com/v1/images/generations"
PEXELS_URL = "https://api.pexels.com/v1/search"
UNSPLASH_URL = "https://api.unsplash.com/search/photos"
PIXABAY_URL = "https://pixabay.com/api/"
CLOUDFLARE_URL = "https://api.cloudflare.com/client/v4/accounts/{conta}/ai/run/{modelo}"

CHAVES = {"cloudflare": "CLOUDFLARE_API_TOKEN", "gemini": "GEMINI_API_KEY", "openai": "OPENAI_API_KEY",
          "pexels": "PEXELS_API_KEY", "unsplash": "UNSPLASH_ACCESS_KEY", "pixabay": "PIXABAY_API_KEY"}
IA = ("cloudflare", "gemini", "openai")
PAGAS = ("gemini", "openai")              # só estas contam no teto mensal (a Cloudflare tem cota grátis diária)
BANCO = ("unsplash", "pixabay", "pexels")
PROPORCOES = ("1:1", "2:3", "3:2", "3:4", "4:3", "4:5", "5:4", "9:16", "16:9", "21:9")
ESTILOS = {
    "foto": "Photorealistic, professional commercial photography, high detail.",
    "3d": ("High-end 3D render, stylized collectible vinyl toy look, soft rounded shapes, subsurface scattering, realistic "
           "materials and micro texture, global illumination, soft contact shadows, cinematic depth of field, octane quality. "
           "Not a photo, not flat vector."),
    "ilustracao": "Polished professional editorial illustration, consistent line and shading, refined palette. Not a photo.",
}
SEM_LETRAS = ("No text, no letters, no words, no numbers, no logos, no watermark, no signature anywhere in the image.")


class SemFonte(RuntimeError):
    pass


class FalhaFonte(RuntimeError):
    def __init__(self, msg: str, pausa: int = 0):
        super().__init__(msg)
        self.pausa = pausa            # segundos sem tentar esta fonte de novo


# ── estado (falhas recentes e uso do mês) ───────────────────────────────────
def _arquivo_estado() -> Path:
    from core.data_paths import data_dir
    return Path(data_dir()) / "imagens_fontes.json"


def _ler() -> dict:
    try:
        return json.loads(_arquivo_estado().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _gravar(d: dict) -> None:
    f = _arquivo_estado()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def _mes() -> str:
    return time.strftime("%Y-%m")


def _chave(fonte: str) -> str:
    v = os.environ.get(CHAVES[fonte], "").strip()
    if fonte == "cloudflare" and not os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip():
        return ""
    return v


def teto_mensal() -> int:
    try:
        return max(0, int(os.environ.get("HAIZEN_IMAGENS_IA_MES", "150")))
    except ValueError:
        return 150


def usadas_no_mes(d: dict | None = None) -> int:
    d = d if d is not None else _ler()
    return sum(int(v.get("mes", {}).get(_mes(), 0)) for k, v in d.items() if k in PAGAS)


def _registrar(fonte: str, ok: bool, erro: str = "", pausa: int = 0) -> None:
    d = _ler()
    e = d.setdefault(fonte, {})
    if ok:
        e["mes"] = {_mes(): int(e.get("mes", {}).get(_mes(), 0)) + 1}
        e.pop("pausa_ate", None)
        e["ultimo_erro"] = ""
    else:
        e["ultimo_erro"] = erro[:300]
        if pausa:
            e["pausa_ate"] = time.time() + pausa
    _gravar(d)


def liberar() -> list[str]:
    """Tira as pausas (ex.: depois de pôr crédito na conta) sem perder a contagem do mês."""
    d = _ler()
    soltas = [f for f, e in d.items() if isinstance(e, dict) and e.pop("pausa_ate", None)]
    _gravar(d)
    return soltas


def situacao() -> dict:
    """Quais fontes estão prontas agora, e por quê as outras não."""
    d, agora = _ler(), time.time()
    fontes = {}
    for f in (*IA, *BANCO):
        e = d.get(f, {})
        if not _chave(f):
            estado = f"sem chave ({CHAVES[f]}" + (" e CLOUDFLARE_ACCOUNT_ID" if f == "cloudflare" else "") + ")"
        elif e.get("pausa_ate", 0) > agora:
            estado = f"em pausa até {time.strftime('%d/%m %H:%M', time.localtime(e['pausa_ate']))}: {e.get('ultimo_erro', '')}"
        else:
            estado = "pronta"
        fontes[f] = {"estado": estado, "pronta": estado == "pronta",
                     "mes": int(e.get("mes", {}).get(_mes(), 0)) if f in IA else None}
    return {"fontes": fontes, "ia_no_mes": usadas_no_mes(d), "teto_ia_mes": teto_mensal(),
            "ordem_ia": ordem_ia()}


def ordem_ia() -> list[str]:
    pedida = [x.strip().lower() for x in os.environ.get("HAIZEN_IMAGENS_ORDEM", "cloudflare,gemini,openai").split(",")]
    return [x for x in pedida if x in IA] + [x for x in IA if x not in pedida]


def _prontas(grupo: tuple[str, ...]) -> list[str]:
    s = situacao()["fontes"]
    lista = ordem_ia() if grupo == IA else list(grupo)
    return [f for f in lista if s[f]["pronta"]]


# ── HTTP ────────────────────────────────────────────────────────────────────
def _req(metodo: str, url: str, corpo: dict | bytes | None = None, cab: dict | None = None, timeout: int = 180) -> bytes:
    dados = corpo if isinstance(corpo, bytes) else json.dumps(corpo).encode() if corpo is not None else None
    h = {"User-Agent": "HAIZEN-Atlas/1.0", **({"Content-Type": "application/json"} if dados else {}), **(cab or {})}
    req = urllib.request.Request(url, data=dados, method=metodo, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        detalhe = e.read().decode("utf-8", "replace")[:400]
        if e.code in (401, 403):
            raise FalhaFonte(f"chave recusada ({e.code}): {detalhe}", pausa=6 * 3600) from None
        if e.code == 429:
            raise FalhaFonte(f"limite ou sem crédito (429): {detalhe}", pausa=900) from None
        if e.code == 402:
            raise FalhaFonte(f"sem crédito (402): {detalhe}", pausa=6 * 3600) from None
        raise FalhaFonte(f"HTTP {e.code}: {detalhe}", pausa=0) from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise FalhaFonte(f"não respondeu ({type(e).__name__}: {e})", pausa=300) from None


def proporcao(largura: int, altura: int) -> str:
    alvo = largura / max(1, altura)
    return min(PROPORCOES, key=lambda p: abs(int(p.split(":")[0]) / int(p.split(":")[1]) - alvo))


def _tamanho_openai(largura: int, altura: int) -> str:
    r = largura / max(1, altura)
    return "1024x1536" if r < 0.9 else "1536x1024" if r > 1.1 else "1024x1024"


# ── geração por IA ──────────────────────────────────────────────────────────
def _gemini(descricao: str, largura: int, altura: int, referencias: list[Path]) -> bytes:
    modelo = os.environ.get("GEMINI_MODELO_IMAGEM", "gemini-3.1-flash-image").strip()
    partes: list[dict] = [{"text": descricao}]
    for r in referencias[:4]:
        mime = "image/png" if r.suffix.lower() == ".png" else "image/webp" if r.suffix.lower() == ".webp" else "image/jpeg"
        partes.append({"inline_data": {"mime_type": mime, "data": base64.b64encode(r.read_bytes()).decode()}})
    config = {"aspectRatio": proporcao(largura, altura), "imageSize": "2K"}
    url = GEMINI_URL.format(modelo=urllib.parse.quote(modelo))
    cab = {"x-goog-api-key": _chave("gemini")}
    for tentativa in (config, {"aspectRatio": config["aspectRatio"]}):      # modelos sem imageSize recusam o campo
        corpo = {"contents": [{"parts": partes}],
                 "generationConfig": {"responseModalities": ["IMAGE"], "imageConfig": tentativa}}
        try:
            resp = json.loads(_req("POST", url, corpo, cab))
            break
        except FalhaFonte as e:
            if "HTTP 400" in str(e) and "imageSize" in tentativa:
                continue
            raise
    for c in resp.get("candidates") or []:
        for p in (c.get("content") or {}).get("parts") or []:
            dado = p.get("inlineData") or p.get("inline_data")
            if dado and dado.get("data"):
                return base64.b64decode(dado["data"])
    motivo = ((resp.get("candidates") or [{}])[0].get("finishReason") or
              (resp.get("promptFeedback") or {}).get("blockReason") or "sem imagem na resposta")
    raise FalhaFonte(f"o Gemini não devolveu imagem ({motivo}): reescreva a descrição")


def _openai(descricao: str, largura: int, altura: int, referencias: list[Path]) -> bytes:
    modelo = os.environ.get("OPENAI_MODELO_IMAGEM", "gpt-image-2.5-flare").strip()
    corpo = {"model": modelo, "prompt": descricao, "size": _tamanho_openai(largura, altura), "quality": "high", "n": 1}
    resp = json.loads(_req("POST", OPENAI_URL, corpo, {"Authorization": f"Bearer {_chave('openai')}"}, timeout=300))
    item = (resp.get("data") or [{}])[0]
    if item.get("b64_json"):
        return base64.b64decode(item["b64_json"])
    if item.get("url"):
        return _req("GET", item["url"], timeout=120)
    raise FalhaFonte("a OpenAI não devolveu imagem")


CLOUDFLARE_MODELO = "@cf/black-forest-labs/flux-2-klein-4b"        # aceita até 4 imagens de referência
CLOUDFLARE_RESERVA = "@cf/black-forest-labs/flux-1-schnell"       # só texto, sai quadrada


def _tamanho_flux2(largura: int, altura: int) -> tuple[int, int]:
    """Mesma proporção da peça, múltiplo de 16 e dentro do que o modelo aceita (256 a 1920 por lado)."""
    k = min(1.0, 1920 / max(largura, altura))
    return tuple(max(256, min(1920, round(v * k / 16) * 16)) for v in (largura, altura))


def _referencia_pequena(arq: Path) -> bytes:
    """As imagens de referência precisam ter menos de 512x512: reduz e grava em PNG."""
    import io
    from PIL import Image
    with Image.open(arq) as im:
        im = im.convert("RGBA")
        fundo = Image.new("RGBA", im.size, (255, 255, 255, 255))
        fundo.alpha_composite(im)
        fundo.thumbnail((504, 504), Image.LANCZOS)
        out = io.BytesIO()
        fundo.convert("RGB").save(out, "PNG")
        return out.getvalue()


def _formulario(campos: dict, arquivos: dict[str, bytes]) -> tuple[bytes, str]:
    import uuid
    lim = uuid.uuid4().hex
    partes = [f'--{lim}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in campos.items()]
    for k, b in arquivos.items():
        partes.append(f'--{lim}\r\nContent-Disposition: form-data; name="{k}"; filename="{k}.png"\r\n'
                      "Content-Type: image/png\r\n\r\n".encode() + b + b"\r\n")
    return b"".join(partes) + f"--{lim}--\r\n".encode(), f"multipart/form-data; boundary={lim}"


def _cloudflare(descricao: str, largura: int, altura: int, referencias: list[Path]) -> bytes:
    """FLUX na Workers AI (cota grátis diária). O FLUX.2 sai na proporção da peça e segue imagens de
    referência; se ele falhar e não houver referência, cai no FLUX.1 schnell (quadrado, recortado)."""
    modelo = os.environ.get("CLOUDFLARE_MODELO_IMAGEM", "").strip() or CLOUDFLARE_MODELO
    conta = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    cab = {"Authorization": f"Bearer {_chave('cloudflare')}"}
    resp = None
    if "flux-2" in modelo:
        w, h = _tamanho_flux2(largura, altura)
        corpo, tipo = _formulario({"prompt": descricao[:2000], "width": w, "height": h},
                                  {f"input_image_{i}": _referencia_pequena(r) for i, r in enumerate(referencias[:4])})
        try:
            resp = json.loads(_req("POST", CLOUDFLARE_URL.format(conta=conta, modelo=modelo), corpo,
                                   {**cab, "Content-Type": tipo}, timeout=240))
        except FalhaFonte as e:
            if e.pausa or referencias:            # sem cota/chave, ou perderia o personagem: não disfarça
                raise
            modelo = CLOUDFLARE_RESERVA
    if resp is None:
        resp = json.loads(_req("POST", CLOUDFLARE_URL.format(conta=conta, modelo=modelo),
                               {"prompt": descricao[:2000], "steps": 8}, cab, timeout=180))
    img = (resp.get("result") or {}).get("image") or ""
    if not img:
        erros = "; ".join(str(e.get("message", e)) for e in resp.get("errors") or []) or "sem imagem na resposta"
        raise FalhaFonte(f"a Cloudflare não devolveu imagem ({erros})", pausa=900 if "limit" in erros.lower() else 0)
    return ajustar(base64.b64decode(img), largura, altura)


def ajustar(dados: bytes, largura: int, altura: int) -> bytes:
    """Recorta no centro para a proporção pedida e amplia com qualidade até o tamanho da peça (PNG)."""
    import io
    try:
        from PIL import Image
    except ImportError:
        return dados
    with Image.open(io.BytesIO(dados)) as im:
        im = im.convert("RGB")
        alvo = largura / max(1, altura)
        w, h = im.size
        if w / h > alvo:
            nw = round(h * alvo)
            im = im.crop(((w - nw) // 2, 0, (w - nw) // 2 + nw, h))
        else:
            nh = round(w / alvo)
            im = im.crop((0, (h - nh) // 2, w, (h - nh) // 2 + nh))
        if im.width < largura:
            im = im.resize((largura, altura), Image.LANCZOS)
        out = io.BytesIO()
        im.save(out, "PNG")
        return out.getvalue()


_GERADORES = {"cloudflare": _cloudflare, "gemini": _gemini, "openai": _openai}


def gerar(descricao: str, saida: Path, largura: int = 1080, altura: int = 1350, fonte: str = "auto",
          referencias: list[Path] | None = None, sem_texto: bool = True, estilo: str = "foto") -> dict:
    """Gera a imagem pela fonte de IA mais viável agora (ou a pedida) e grava em `saida`."""
    candidatas = _prontas(IA) if fonte == "auto" else [fonte] if fonte in IA else []
    if fonte in IA and not _chave(fonte):
        raise SemFonte(f"{fonte} sem chave ({CHAVES[fonte]})")
    if usadas_no_mes() >= teto_mensal():
        candidatas = [f for f in candidatas if f not in PAGAS]
        if not candidatas:
            raise SemFonte(f"chegou ao teto de {teto_mensal()} imagens pagas por IA neste mês (HAIZEN_IMAGENS_IA_MES): "
                           "use fotos do banco (buscar_fotos) ou o material do cliente")
    if not candidatas:
        raise SemFonte("nenhuma fonte de IA pronta agora: " + "; ".join(
            f"{f}: {v['estado']}" for f, v in situacao()["fontes"].items() if f in IA))
    if referencias and len(candidatas) > 1:       # a OpenAI aqui não recebe referência: fica por último
        candidatas = sorted(candidatas, key=lambda f: f == "openai")
    # as regras vão ANTES da cena: descrição longa é cortada no fim
    texto = " ".join(x for x in (ESTILOS.get(estilo, ESTILOS["foto"]), SEM_LETRAS if sem_texto else "") if x)
    texto += "\n\n" + descricao.strip()
    erros = []
    for f in candidatas:
        try:
            dados = _GERADORES[f](texto, largura, altura, list(referencias or []))
        except FalhaFonte as e:
            _registrar(f, False, str(e), e.pausa)
            erros.append(f"{f}: {e}")
            continue
        saida.parent.mkdir(parents=True, exist_ok=True)
        saida.write_bytes(dados)
        _registrar(f, True)
        r = {"arquivo": str(saida), "fonte": f, "tentativas": erros}
        if referencias and f == "openai":
            r["aviso"] = "esta fonte não usou as imagens de referência: confira se o personagem/objeto ficou igual"
        return r
    raise SemFonte("nenhuma fonte de IA conseguiu gerar: " + " | ".join(erros))


# ── banco de fotos ──────────────────────────────────────────────────────────
def _orientacao(o: str) -> dict:
    return {"vertical": ("portrait", "portrait"), "horizontal": ("landscape", "landscape"),
            "quadrada": ("square", "squarish")}.get(o, ("", ""))


def _pexels(busca: str, orientacao: str, n: int) -> list[dict]:
    q = {"query": busca, "per_page": n, **({"orientation": _orientacao(orientacao)[0]} if _orientacao(orientacao)[0] else {})}
    resp = json.loads(_req("GET", PEXELS_URL + "?" + urllib.parse.urlencode(q), cab={"Authorization": _chave("pexels")}))
    return [{"fonte": "pexels", "id": str(p["id"]), "url": p["src"].get("original") or p["src"].get("large2x"),
             "largura": p.get("width"), "altura": p.get("height"), "autor": p.get("photographer", ""),
             "pagina": p.get("url", ""), "descricao": p.get("alt", "")} for p in resp.get("photos") or []]


def _unsplash(busca: str, orientacao: str, n: int) -> list[dict]:
    q = {"query": busca, "per_page": n, **({"orientation": _orientacao(orientacao)[1]} if _orientacao(orientacao)[1] else {})}
    resp = json.loads(_req("GET", UNSPLASH_URL + "?" + urllib.parse.urlencode(q),
                           cab={"Authorization": f"Client-ID {_chave('unsplash')}", "Accept-Version": "v1"}))
    return [{"fonte": "unsplash", "id": p["id"], "url": p["urls"]["raw"] + "&w=2400&q=85&fm=jpg",
             "largura": p.get("width"), "altura": p.get("height"), "autor": (p.get("user") or {}).get("name", ""),
             "pagina": (p.get("links") or {}).get("html", ""), "descricao": p.get("alt_description") or "",
             "registrar_download": (p.get("links") or {}).get("download_location", "")}
            for p in resp.get("results") or []]


def _pixabay(busca: str, orientacao: str, n: int) -> list[dict]:
    q = {"key": _chave("pixabay"), "q": busca[:100], "image_type": "photo", "safesearch": "true",
         "per_page": max(3, min(n, 20)), **({"orientation": "vertical" if orientacao == "vertical" else "horizontal"}
                                             if orientacao in ("vertical", "horizontal") else {})}
    resp = json.loads(_req("GET", PIXABAY_URL + "?" + urllib.parse.urlencode(q)))
    return [{"fonte": "pixabay", "id": str(p["id"]), "url": p.get("largeImageURL") or p.get("webformatURL"),
             "largura": p.get("imageWidth"), "altura": p.get("imageHeight"), "autor": p.get("user", ""),
             "pagina": p.get("pageURL", ""), "descricao": p.get("tags", "")} for p in (resp.get("hits") or [])[:n]]


_BANCOS = {"pexels": _pexels, "unsplash": _unsplash, "pixabay": _pixabay}


def buscar_fotos(busca: str, pasta: Path, orientacao: str = "vertical", quantidade: int = 6) -> dict:
    """Busca nos bancos prontos, baixa as melhores e grava os créditos (licença de uso comercial livre)."""
    prontas = _prontas(BANCO)
    if not prontas:
        raise SemFonte("nenhum banco de fotos pronto: " + "; ".join(
            f"{f}: {v['estado']}" for f, v in situacao()["fontes"].items() if f in BANCO))
    quantidade = max(1, min(quantidade, 12))
    achadas, erros = [], []
    por_banco = max(2, -(-quantidade // len(prontas)))
    for f in prontas:
        try:
            achadas += _BANCOS[f](busca, orientacao, por_banco)
        except FalhaFonte as e:
            _registrar(f, False, str(e), e.pausa)
            erros.append(f"{f}: {e}")
    achadas = sorted(achadas, key=lambda x: -(int(x.get("largura") or 0) * int(x.get("altura") or 0)))[:quantidade]
    if not achadas:
        raise SemFonte("nada encontrado" + (": " + " | ".join(erros) if erros else ": tente outras palavras (em inglês funciona melhor)"))
    pasta.mkdir(parents=True, exist_ok=True)
    arquivos, creditos = [], []
    for i, a in enumerate(achadas, 1):
        destino = pasta / f"{a['fonte']}-{a['id']}.jpg"
        try:
            if not destino.exists():
                destino.write_bytes(_req("GET", a["url"], timeout=120))
            if a.get("registrar_download"):          # exigido pelas regras da Unsplash quando a foto é usada
                try:
                    _req("GET", a["registrar_download"], cab={"Authorization": f"Client-ID {_chave('unsplash')}"}, timeout=20)
                except FalhaFonte:
                    pass
        except FalhaFonte as e:
            erros.append(f"{a['fonte']} {a['id']}: {e}")
            continue
        arquivos.append({"arquivo": str(destino), "fonte": a["fonte"], "autor": a["autor"], "pagina": a["pagina"],
                         "tamanho": f"{a.get('largura')}x{a.get('altura')}", "descricao": a["descricao"][:120]})
        creditos.append(f"{destino.name}: foto de {a['autor']} ({a['fonte'].capitalize()}) {a['pagina']}")
    if creditos:
        with (pasta / "creditos.txt").open("a", encoding="utf-8") as fh:
            fh.write("\n".join(creditos) + "\n")
    return {"fotos": arquivos, "erros": erros}

"""Ferramentas de produção dos agentes como servidor MCP (sem depender do terminal).

No Windows o Claude Code pode rodar comandos pelo PowerShell em vez do Bash, e
as permissões "Bash(python:*)" deixam de valer: o agente ficava sem conseguir
renderizar nada. Aqui as mesmas ferramentas (render, animar, vídeo, quadros,
ffmpeg, scripts python) viram ferramentas próprias, liberadas por nome.

Tudo o que é GRAVADO precisa ficar dentro da pasta do trabalho
(HAIZEN_TRABALHO_PASTA). Ler pode ser de qualquer pasta liberada (cliente).
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

_RAIZ = Path(__file__).resolve().parents[2]
if str(_RAIZ) not in sys.path:
    sys.path.insert(0, str(_RAIZ))

try:                                      # mcp 2.x
    from mcp.server.mcpserver import MCPServer as FastMCP  # noqa: E402
except ImportError:                       # mcp 1.x
    from mcp.server.fastmcp import FastMCP  # noqa: E402

FERRAMENTAS = Path(__file__).resolve().parent / "ferramentas.py"
mcp = FastMCP("producao", instructions=(
    "Ferramentas de produção da HAIZEN: ver o material do cliente, renderizar HTML em PNG/JPG/PDF, animar HTML "
    "em MP4, montar vídeos, extrair quadros para conferir, rodar ffmpeg e scripts python. Tudo o que for "
    "gravado fica na pasta do trabalho."))


def _pasta() -> Path:
    p = os.environ.get("HAIZEN_TRABALHO_PASTA", "").strip()
    if not p:
        raise RuntimeError("pasta do trabalho não definida")
    return Path(p).resolve()


def _dentro(caminho: str, gravar: bool = True) -> Path:
    """Caminhos relativos são da pasta do trabalho; para gravar, precisa estar dentro dela."""
    p = Path(caminho)
    p = (p if p.is_absolute() else _pasta() / p).resolve()
    if gravar and _pasta() != p and _pasta() not in p.parents:
        raise ValueError(f"só dá para gravar dentro da pasta do trabalho ({_pasta()}), não em {p}")
    return p


def _rodar(args: list[str], timeout: int = 1800) -> str:
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    # stdin fechado: o ffmpeg lê o teclado e, num servidor MCP, o "teclado" é o canal
    # de conversa com o Claude — ele travava e derrubava a conexão.
    r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(_pasta()),
                       stdin=subprocess.DEVNULL,
                       env=env, timeout=timeout)
    saida = ((r.stdout or "") + ("\n" + r.stderr if r.stderr else "")).strip()
    if r.returncode != 0:
        raise RuntimeError(f"falhou (código {r.returncode}): {saida[-3000:]}")
    return saida[-6000:] or "ok"


def _exe_ffmpeg() -> str:
    """O ffmpeg sem derrubar o servidor (a ferramenta original encerra o processo se faltar)."""
    from haizen.producao.ferramentas import ffmpeg as achar
    try:
        return achar()
    except SystemExit as e:
        raise RuntimeError(str(e) or "ffmpeg não encontrado: rode instalar-producao.bat") from None


def _ferr(*args: str, timeout: int = 1800) -> str:
    return _rodar([sys.executable, str(FERRAMENTAS), *args], timeout)


@mcp.tool()
def verificar() -> str:
    """Confere se o ffmpeg e o navegador de renderização estão prontos."""
    return _ferr("verificar", timeout=120)


@mcp.tool()
def inventario(pasta: str, maximo: int = 60) -> str:
    """Lista o material de uma pasta (logos, fotos, vídeos com duração, fontes, peças antigas)."""
    return _ferr("inventario", str(_dentro(pasta, gravar=False)), "--max", str(maximo), timeout=300)


@mcp.tool()
def cores(imagem: str, quantidade: int = 6) -> str:
    """As cores principais de um logo ou peça (hex)."""
    return _ferr("cores", str(_dentro(imagem, gravar=False)), "-n", str(quantidade), timeout=120)


@mcp.tool()
def render(html: str, saida: str, largura: int, altura: int, pagina_inteira: bool = False, escala: float = 1) -> str:
    """HTML → PNG/JPG no tamanho exato (ou PDF se saida terminar em .pdf). As animações CSS
    terminam antes da captura."""
    args = ["render", str(_dentro(html, gravar=False)), str(_dentro(saida)), "--largura", str(largura),
            "--altura", str(altura), "--escala", str(escala)]
    return _ferr(*(args + (["--pagina-inteira"] if pagina_inteira else [])), timeout=600)


@mcp.tool()
def animar(html: str, saida: str, largura: int = 1080, altura: int = 1920, segundos: float = 8, fps: int = 30,
           musica: str = "") -> str:
    """HTML com animações → MP4, quadro a quadro no tempo exato. Funciona com CSS @keyframes, GSAP (exponha
    `window.timeline = gsap.timeline()`), Lottie (lottie-web) e uma função `window.quadro(ms)`.
    Confere sozinho os elementos parados que ficaram cortados (borda do vídeo, caixa com overflow, texto
    maior que a caixa) e texto na faixa coberta pela interface do Reels: se a saída trouxer CONFERIR,
    corrija o HTML (tamanho, quebra de linha, posição) e gere de novo. Não entregue com CONFERIR."""
    args = ["animar", str(_dentro(html, gravar=False)), str(_dentro(saida)), "--largura", str(largura),
            "--altura", str(altura), "--segundos", str(segundos), "--fps", str(fps)]
    if musica:
        args += ["--musica", str(_dentro(musica, gravar=False))]
    return _ferr(*args, timeout=1800)


VISUAL = Path(__file__).resolve().parent / "visual.py"
KIT = Path(__file__).resolve().parent / "kit"


def _vis(*args: str, timeout: int = 900) -> str:
    return _rodar([sys.executable, str(VISUAL), *args], timeout)


@mcp.tool()
def referencias(tema: str, video: bool = False, fontes: str = "", a_pedido_do_dono: bool = False) -> str:
    """PESQUISA VISUAL. `tema` curto, em português e literal, como uma pessoa busca no Pinterest: "criativo de natal",
    "criativo de ano novo loja masculina", "criativo pousada praia". Traz uma grade numerada (Pinterest + Designi + Behance)
    e as peças em alta em fontes/referencias/pinterest-<tema>/. Abra a grade com Read e fique só com as que são do mesmo
    assunto e tipo de peça do pedido. `video=True` busca anúncios em vídeo. `fontes` opcional: "pinterest,designi,behance,
    dribbble,meta_ads,designspiration". No máximo 4 buscas por trabalho; `a_pedido_do_dono=True` só quando ele pedir outra referência."""
    from haizen.producao import foco
    certo, aviso = foco.focar(tema, _pasta(), a_pedido_do_dono)
    if not certo:
        return aviso
    return aviso + _vis("referencias", *certo.split(), "--pasta", str(_dentro("fontes/referencias")), *(["--video"] if video else []),
                        "--fontes", fontes or ("pinterest,meta_ads" if video else "pinterest,designi,behance"), timeout=600)


@mcp.tool()
def ver_site(url: str, saida: str = "", largura: int = 1440, altura: int = 2200) -> str:
    """Captura uma página inteira (projeto do Behance, Dribbble, site do cliente, concorrente) em JPG para você ver
    com Read, rolando até o fim, e lista as URLs das imagens grandes (no Behance, as peças em alta): baixe as que
    importam com `baixar_imagens` e abra uma a uma para decupar."""
    saida = saida or f"fontes/referencias/site-{abs(hash(url)) % 10**8}.jpg"
    return _vis("ver-site", url, str(_dentro(saida)), "--largura", str(largura), "--altura", str(altura), timeout=300)


@mcp.tool()
def remotion_projeto(nome: str) -> str:
    """Cria (ou reabre) um projeto Remotion para motion graphics deste trabalho, fora do Drive, já com tudo
    instalado. Escreva as cenas em <projeto>/src (Root.tsx registra as <Composition>, 1080x1920 para
    Reels/Stories, 1080x1350 feed, 30 fps). Use as skills remotion-* para o código. Fotos/logos/clipes
    do cliente: copie para <projeto>/public e use staticFile(). NÃO abra o Remotion Studio (não há tela):
    confira com `remotion_quadro` e exporte com `remotion_render`."""
    from haizen.producao import remotion
    p = remotion.criar_projeto(f"{Path(os.environ.get('HAIZEN_TRABALHO_PASTA', 'trabalho')).name}-{nome}")
    return f"Projeto: {p}\nCódigo em {p / 'src'}; arquivos do cliente em {p / 'public'}."


@mcp.tool()
def remotion_quadro(projeto: str, composicao: str, segundo: float, saida: str, fps: int = 30) -> str:
    """Um quadro PNG da composição no segundo pedido, para conferir (abra com Read) antes de exportar."""
    from haizen.producao import remotion
    alvo = remotion.quadro(remotion.projeto(projeto), composicao, int(segundo * fps), _dentro(saida))
    return f"OK {alvo}"


@mcp.tool()
def remotion_render(projeto: str, composicao: str, saida: str) -> str:
    """Exporta a composição em MP4 para a pasta do trabalho (ex.: "fontes/motion.mp4" ou o nome final).
    Depois dá para usar `mixar` (narração/música) e `legendar` nele, como em qualquer vídeo."""
    from haizen.producao import remotion
    try:
        alvo = remotion.render(remotion.projeto(projeto), composicao, _dentro(saida))
    except RuntimeError as e:
        return f"ERRO: {e}"
    return f"OK {alvo}"


@mcp.tool()
def decupar_referencia(video: str, saida: str = "") -> str:
    """Decupa um vídeo de referência: acha cada cena/beat (também em fusões e morphs), monta uma prancha
    com início e meio de cada cena e os tempos. Use em TODO vídeo de referência antes de roteirizar."""
    from haizen.producao import decupagem
    v = _dentro(video, gravar=False)
    alvo = _dentro(saida or f"fontes/decupagem/{v.stem[:40]}.jpg")
    return decupagem.decupar(v, alvo)


@mcp.tool()
def hyperframes_projeto(nome: str, formato: str = "16:9", arquivos: list[str] | None = None) -> str:
    """Cria (ou reabre) um projeto HyperFrames deste trabalho, fora do Drive: o vídeo é o index.html com
    GSAP (data-start/data-duration nas cenas). formato: "16:9", "9:16", "1:1" ou "4:5". `arquivos`: logos,
    fotos, clipes e trilhas do cliente/trabalho a copiar para assets/ (use "assets/<nome>" no HTML).
    Siga a skill `hyperframes` (carregue antes), troque `npx hyperframes ...` pelas ferramentas
    hyperframes_* e NUNCA use share/publish/cloud."""
    from haizen.producao import hyperframes as hf
    arqs = [_dentro(a, gravar=False) for a in (arquivos or [])[:60]]
    p = hf.criar_projeto(f"{_pasta().name}-{nome}", formato, arqs)
    assets = sorted(x.name for x in (p / "assets").iterdir()) if (p / "assets").is_dir() else []
    return f"Projeto: {p}\nHTML: {p / 'index.html'}\nassets/: {', '.join(assets) or '(vazio)'}"


@mcp.tool()
def hyperframes_arquivos(projeto: str, arquivos: list[str]) -> str:
    """Copia mais arquivos (do cliente ou do trabalho) para assets/ do projeto HyperFrames."""
    from haizen.producao import hyperframes as hf
    feitos = hf.copiar_arquivos(hf.projeto(projeto), [_dentro(a, gravar=False) for a in arquivos[:60]])
    return "Copiados: " + (", ".join(feitos) or "nada (arquivo não existe?)")


@mcp.tool()
def hyperframes_checar(projeto: str) -> str:
    """lint + check do HyperFrames: erros de estrutura, layout (texto vazando/cortado), contraste e o
    passe de craft (trechos mortos, cenas vazias, texto que não dá tempo de ler). Corrija tudo."""
    from haizen.producao import hyperframes as hf
    try:
        return hf.checar(hf.projeto(projeto))
    except RuntimeError as e:
        return f"ERRO: {e}"


@mcp.tool()
def hyperframes_quadros(projeto: str, segundos: list[float] | None = None, referencia: str = "",
                        pasta: str = "fontes/quadros-motion") -> str:
    """Fotos do vídeo nos segundos pedidos (sem segundos: o conjunto de revisão, início e meio de cada
    cena). Com `referencia` (um vídeo), salva também o quadro da referência no mesmo instante, para
    comparar. Abra os PNGs com Read: é assim que você VÊ o vídeo."""
    from haizen.producao import hyperframes as hf
    try:
        fotos = hf.quadros(hf.projeto(projeto), list(segundos or []), _dentro(pasta),
                           _dentro(referencia, gravar=False) if referencia else None)
    except RuntimeError as e:
        return f"ERRO: {e}"
    return "\n".join(str(f) for f in fotos) or "nenhum quadro gerado"


@mcp.tool()
def hyperframes_catalogo(busca: str = "", tag: str = "") -> str:
    """Busca nos ~450 blocos prontos do HyperFrames (transições, tipografia cinética, títulos, 3D,
    movimentos de câmera, grão, máscaras...). Use ANTES de construir à mão qualquer efeito com nome."""
    from haizen.producao import hyperframes as hf
    try:
        return hf.catalogo(busca, tag)
    except RuntimeError as e:
        return f"ERRO: {e}"


@mcp.tool()
def hyperframes_adicionar(projeto: str, bloco: str) -> str:
    """Instala um bloco do catálogo no projeto (código editável) e devolve o trecho para incluir no HTML."""
    from haizen.producao import hyperframes as hf
    try:
        return hf.adicionar(hf.projeto(projeto), bloco)
    except (RuntimeError, ValueError) as e:
        return f"ERRO: {e}"


@mcp.tool()
def hyperframes_render(projeto: str, saida: str, qualidade: str = "looks", fps: int = 30) -> str:
    """Exporta o vídeo em MP4 para a pasta do trabalho. qualidade: "draft" (rascunho rápido, para
    conferir), "looks" (padrão) ou "delivery" (entrega final). Depois dá para `mixar` e `legendar`."""
    from haizen.producao import hyperframes as hf
    try:
        alvo = hf.render(hf.projeto(projeto), _dentro(saida), qualidade, fps)
    except RuntimeError as e:
        return f"ERRO: {e}"
    return f"OK {alvo}"


@mcp.tool()
def baixar_video(url: str, pasta: str = "fontes/videos", perfil: str = "") -> str:
    """Baixa o vídeo (ou as fotos) de um link do pedido: Instagram (reel, post, carrossel), YouTube,
    TikTok e outros. Instagram vai pela API da Meta da agência: acha posts das contas ligadas e, com
    perfil="@usuario", de outras contas profissionais. Use SEMPRE que o pedido trouxer links de vídeo,
    antes de montar; depois confira com `folha_de_contato`."""
    from haizen.producao import midia_web
    return midia_web.baixar_video(url, _dentro(pasta), perfil)


@mcp.tool()
def baixar_imagens(urls: list[str], pasta: str = "fontes/referencias") -> str:
    """Baixa em alta as imagens de referência escolhidas (links do .json da pesquisa ou do ver_site)."""
    return _vis("baixar", str(_dentro(pasta)), *urls[:15], timeout=300)


@mcp.tool()
def prancha(imagens: list[str], saida: str = "fontes/referencias/prancha.jpg", colunas: int = 3,
            legendas: bool = True) -> str:
    """Junta várias imagens numa prancha só: para montar o moodboard ou comparar suas versões lado a lado
    (mais barato do que abrir uma por uma)."""
    return _vis("prancha", str(_dentro(saida)), *[str(_dentro(i, gravar=False)) for i in imagens[:24]],
                "--colunas", str(colunas), *(["--legendas"] if legendas else []), timeout=300)


@mcp.tool()
def folha_de_contato(video: str, saida: str = "", quadros: int = 12) -> str:
    """Folha de contato do vídeo (N quadros em grade com o tempo): confira ritmo, legibilidade e transições
    de uma vez só."""
    v = _dentro(video, gravar=False)
    saida = saida or f"fontes/quadros/{v.stem}-contato.jpg"
    return _vis("contato", str(v), str(_dentro(saida)), "--quadros", str(quadros), timeout=600)


@mcp.tool()
def fotos_do_produto(produto: str, site: str = "", busca: str = "") -> str:
    """Fotos do PRODUTO do anúncio. Primeiro acha o produto no site da loja do cliente (nome exato, preço, fotos) e depois
    procura na internet fotos profissionais do MESMO produto (modelo vestindo, estúdio). `produto`: como a loja chama
    ("polo ralph lauren masculina azul marinho"). `site`: domínio da loja; vazio = o do cadastro. `busca`: o nome do
    produto em inglês, como a marca chama, para achar fotos com modelo ("polo ralph lauren custom slim fit mesh navy"). Salva em fontes/produto,
    com uma folha numerada: abra com Read e COMPARE com a foto do site. Só vale a da internet que for o mesmo produto
    (cor, bordado, gola). Prefira gente vestindo, foto grande e fundo limpo."""
    import json
    from haizen.producao import fotos
    if not site:
        try:
            site = json.loads((_pasta() / "fontes" / "cliente.json").read_text(encoding="utf-8")).get("site") or ""
        except (OSError, ValueError):
            pass
    r = fotos.do_produto(produto, _pasta(), site, busca=busca)
    linhas = []
    if not site:
        linhas.append("AVISO: sem o site da loja no cadastro. Ache com WebSearch (nome da loja) e chame de novo passando `site`.")
    linhas += [f"PRODUTO NO SITE: {p['nome']} | R$ {p['preco'] or '?'}" + (f" (de R$ {p['de']})" if p.get("de") else "") + f" | {p['link']}" for p in r["produtos"]]
    linhas += [f"{x['n']}. {x['arquivo']} ({x['tamanho']}, {x['origem']}: {x['titulo'][:70]})" for x in r["fotos"]]
    linhas += [f"FOLHA para olhar: {r['folha']}"] if r["folha"] else ["Nenhuma foto encontrada: use o acervo do cliente."]
    return "\n".join(linhas + [f"AVISO: {a}" for a in r["avisos"]])


@mcp.tool()
def montar_peca(modelo: str, saida: str, dados: dict, formato: str = "feed") -> str:
    """Monta a peça num LAYOUT PRONTO (composição, etiquetas, fita e tipografia já resolvidas). formato: feed (1080x1350),
    stories (1080x1920) ou quadrado. Modelos e campos: rode `modelos_de_layout()`. Logos e cores da marca entram sozinhos do
    kit; em `dados` vão os textos e as fotos (caminhos). `recorte` = PNG sem fundo feito com `recortar`. Ajuste fino da pessoa:
    recorte_largura, recorte_x, recorte_y (px). ABRA o PNG com Read e corrija até ficar perfeito."""
    import json
    from haizen.producao import layouts
    d = {}
    try:
        d = json.loads((_pasta() / "fontes" / "cliente.json").read_text(encoding="utf-8")).get("layout") or {}
    except (OSError, ValueError):
        pass

    def caminho(x):
        return str(_dentro(x, gravar=False))
    novos = dict(dados or {})
    for k in ("recorte", "recorte2", "detalhe_foto", "logo_escura", "logo_clara", "simbolo_claro", "simbolo_escuro"):
        if novos.get(k):
            novos[k] = caminho(novos[k])
    for k in ("fundo", "foto"):
        f = novos.get(k)
        if not f:
            continue
        novos[k] = {**f, "foto": caminho(f["foto"])} if isinstance(f, dict) else caminho(f)
    for k in ("fotos", "detalhes", "itens"):
        novos[k] = [{**x, "foto": caminho(x["foto"])} if isinstance(x, dict) and x.get("foto") else caminho(x) if isinstance(x, str) else x for x in novos.get(k) or []]
    alvo = _dentro(saida)
    try:
        r = layouts.montar(modelo, {**d, **novos}, alvo, formato, _dentro(f"fontes/{alvo.stem}.html"))
    except ValueError as e:
        return f"ERRO: {e}"
    layouts.anotar_direcao(_pasta(), modelo, {**d, **novos})
    return f"OK {r['arquivo']}" + "".join(f"\nCONFERIR: {a}" for a in r["avisos"])


@mcp.tool()
def modelos_de_layout() -> str:
    """Os layouts prontos: quando usar cada um e os campos."""
    from haizen.producao import layouts
    return "\n".join(f"- {k}: {v}" for k, v in layouts.MODELOS.items()) + (
        "\nOs de CONCEITO são uma ideia visual cada um: comece por eles e escolha o que faz a imagem DIZER a sua frase. Os outros são de catálogo, qualidade e oferta."
        "\nNos de conceito: titulo = uma linha de apoio (quebre com \\n), chamada = ação em 2 ou 3 palavras, preco só se o pedido tiver, fonte = moderna ou classica."
        "\nCampos comuns: cor_marca e cor_clara (#RRGGBB, opcionais), fita (texto curto da faixa; vazio = sem faixa), recorte. Em fotos/detalhes, cada item pode ser "
        "{foto, texto, foco: \"50% 30%\", zoom: \"180%\"}: use foco e zoom para mostrar a gola, o bordado, o tecido (100% = a foto cobre o quadro; 300% = close).")


@mcp.tool()
def recortar(imagem: str, saida: str, modelo: str = "birefnet-general", refinar: bool = False) -> str:
    """Tira o fundo da foto (produto, pessoa) e salva PNG transparente, pronto para compor com sombra.
    Gera também <saida>_conferir.jpg (original | escuro | magenta): ABRA e confira antes de usar; se
    faltar pedaço do produto (comum em peça clara sobre fundo claro) ou sobrar fundo, tente
    modelo="isnet-general-use" ou refinar=True, ou outra foto. Na 1ª vez baixa o modelo (minutos)."""
    args = ["recortar", str(_dentro(imagem, gravar=False)), str(_dentro(saida)), "--modelo", modelo]
    if refinar:
        args.append("--refinar")
    return _vis(*args, timeout=2400)


@mcp.tool()
def tratar_foto(imagem: str, saida: str, estilo: str = "vivo", vinheta: float = 0.0, granulado: float = 0.0) -> str:
    """Tratamento de cor coerente para a série (use o MESMO estilo em todas as fotos): vivo, quente, frio, pb,
    cinema, suave. vinheta 0–0.4, granulado 0–0.08."""
    return _vis("tratar", str(_dentro(imagem, gravar=False)), str(_dentro(saida)), "--estilo", estilo,
                "--vinheta", str(vinheta), "--granulado", str(granulado), timeout=300)


@mcp.tool()
def kit_de_design() -> str:
    """Copia o kit da HAIZEN para fontes/kit/ (CSS com tipografia forte, texturas, selos, CTA, zonas seguras;
    motion.js para vídeo) e lista os modelos de layout com quando usar cada um. Copie o modelo escolhido para
    fontes/<peca>.html e reescreva com a marca do cliente — o modelo é ponto de partida, não a peça."""
    import shutil
    destino = _dentro("fontes/kit")
    destino.mkdir(parents=True, exist_ok=True)
    for f in ("haizen-kit.css", "motion.js"):
        shutil.copy2(KIT / f, destino / f)
    (destino / "modelos").mkdir(exist_ok=True)
    linhas = ["Kit em fontes/kit/ (haizen-kit.css, motion.js). Modelos em fontes/kit/modelos/ — copie para fontes/ "
              "(o link do CSS é kit/haizen-kit.css):"]
    for m in sorted((KIT / "modelos").glob("*.html")):
        shutil.copy2(m, destino / "modelos" / m.name)
        texto = m.read_text(encoding="utf-8")
        ini = texto.find("<!--")
        resumo = " ".join(texto[ini + 4:texto.find("-->", ini)].split()) if ini >= 0 else ""
        linhas.append(f"- {m.name}: {resumo[:330]}")
    return "\n".join(linhas)


@mcp.tool()
def legendar(video: str, saida: str, palavras_por_vez: int = 4, cor_destaque: str = "#FFD400",
             fonte: str = "Montserrat ExtraBold", palavras: str = "", atraso: float = 0) -> str:
    """Legenda queimada a partir da fala do vídeo (Whisper local, palavra a palavra, a falada em destaque).
    Grava também o .srt. Use a cor de destaque da marca. Se a voz é uma narração feita com `narrar`,
    passe palavras="fontes/narracao.json" e o mesmo atraso do `mixar`: os tempos ficam exatos."""
    args = ["legendar", str(_dentro(video, gravar=False)), str(_dentro(saida)), "--por-linha",
            str(palavras_por_vez), "--cor", cor_destaque, "--fonte", fonte]
    if palavras:
        args += ["--palavras", str(_dentro(palavras, gravar=False)), "--atraso", str(atraso)]
    return _ferr(*args, timeout=1800)


@mcp.tool()
def video(saida: str, entradas: list[str], largura: int = 1080, altura: int = 1920, dur_imagem: float = 3,
          max_clipe: float = 5, zoom: bool = False, musica: str = "") -> str:
    """Junta imagens e clipes num vídeo (cortes dos clipes, zoom lento nas fotos, música opcional)."""
    args = ["video", str(_dentro(saida)), "--entradas", *[str(_dentro(e, gravar=False)) for e in entradas],
            "--largura", str(largura), "--altura", str(altura), "--dur-imagem", str(dur_imagem),
            "--max-clipe", str(max_clipe)]
    if zoom:
        args.append("--zoom")
    if musica:
        args += ["--musica", str(_dentro(musica, gravar=False))]
    return _ferr(*args, timeout=1800)


@mcp.tool()
def narrar(texto: str, saida: str = "fontes/narracao.mp3", voz: str = "masculina", velocidade: str = "+0%",
           estabilidade: float = 0.45, estilo: float = 0.25, modelo: str = "") -> str:
    """Narração natural em português a partir do roteiro (o texto ou um .txt da pasta), com as vozes da
    ElevenLabs da agência (se a chave estiver configurada; senão uma voz simples).
    voz: "masculina", "feminina" ou o nome de uma voz de `vozes()` (o pedido ou o guia da marca podem
    dizer qual). velocidade "+10%" acelera, "-10%" desacelera. estabilidade menor (0.3) = mais expressiva,
    maior (0.6) = mais uniforme; estilo 0–1 = mais interpretação (0.2–0.4 para comercial).
    Pontuação comanda as pausas e a entonação: use vírgulas, reticências e frases curtas.
    Marcações entre [ ] ou ( ) não são lidas. Grava o .json com o tempo de cada palavra (use em
    `legendar(..., palavras=...)`) e o .srt. Gasta créditos da ElevenLabs: gere de novo só se precisar."""
    t = texto if len(texto) > 260 or not texto.lower().endswith((".txt", ".md")) else str(_dentro(texto, gravar=False))
    args = ["narrar", t, str(_dentro(saida)), "--voz", voz, "--velocidade", velocidade,
            "--estabilidade", str(estabilidade), "--estilo", str(estilo)]
    if modelo:
        args += ["--modelo", modelo]
    return _ferr(*args, timeout=900)


@mcp.tool()
def vozes(idioma: str = "pt-BR") -> str:
    """As vozes disponíveis para a narração (as da conta ElevenLabs da agência, com gênero e sotaque)."""
    return _ferr("vozes", "--idioma", idioma, timeout=120)


@mcp.tool()
def trilhas(clima: str = "") -> str:
    """As músicas livres de direitos da biblioteca da agência (pasta "JARVIS - trilhas" no Drive), com o
    clima (subpasta: animada, corporativa, emocional...) e a duração. Filtre por clima ou nome."""
    return _ferr("trilhas", "--clima", clima, timeout=300)


@mcp.tool()
def mixar(video: str, saida: str, narracao: str = "", musica: str = "", volume_musica: float = 0.18,
          atraso: float = 0.3, manter_audio: bool = False, estender: bool = False) -> str:
    """Põe narração e/ou música de fundo num vídeo pronto. A música entra em loop até o fim, abaixa
    sozinha quando a voz fala (ducking), entra e sai suave, e o áudio final fica a -14 LUFS (volume das
    redes). volume_musica 0.12–0.25 debaixo de voz. atraso: segundos até a voz começar.
    manter_audio mantém o som original do vídeo; estender congela o último quadro se a voz for mais longa."""
    args = ["mixar", str(_dentro(video, gravar=False)), str(_dentro(saida)), "--volume-musica", str(volume_musica),
            "--atraso", str(atraso)]
    if narracao:
        args += ["--narracao", str(_dentro(narracao, gravar=False))]
    if musica:
        args += ["--musica", str(_dentro(musica, gravar=False))]
    if manter_audio:
        args.append("--manter-audio")
    if estender:
        args.append("--estender")
    return _ferr(*args, timeout=1800)


@mcp.tool()
def quadros(video: str, segundos: list[float], pasta_saida: str = "fontes/quadros") -> list[str]:
    """Extrai quadros de um vídeo (JPG) nos segundos pedidos, para você abrir e conferir."""
    origem = _dentro(video, gravar=False)
    destino = _dentro(pasta_saida)
    destino.mkdir(parents=True, exist_ok=True)
    feitos = []
    for s in segundos[:20]:
        alvo = destino / f"{origem.stem}-{float(s):05.1f}s.jpg"
        _rodar([_exe_ffmpeg(), "-nostdin", "-y", "-loglevel", "error", "-ss", str(s), "-i", str(origem), "-frames:v", "1", "-q:v", "3",
                str(alvo)], timeout=120)
        feitos.append(str(alvo))
    return feitos


@mcp.tool()
def ffmpeg(argumentos: list[str]) -> str:
    """Roda o ffmpeg com estes argumentos (sem o "ffmpeg" no começo). O ÚLTIMO argumento é o
    arquivo de saída e precisa ficar na pasta do trabalho."""
    if not argumentos:
        raise ValueError("faltam os argumentos")
    args = list(argumentos)
    args[-1] = str(_dentro(args[-1]))
    return _rodar([_exe_ffmpeg(), "-hide_banner", "-nostdin", *args], timeout=1800)


@mcp.tool()
def python(script: str, argumentos: list[str] | None = None) -> str:
    """Roda um script python que VOCÊ gravou na pasta do trabalho (ex.: fontes/gerar_planilha.py),
    com a pasta do trabalho como diretório atual. Use para planilhas, ler .docx/.pdf, tratar imagens."""
    s = _dentro(script)
    if s.suffix.lower() != ".py" or not s.is_file():
        raise ValueError("o script precisa ser um .py dentro da pasta do trabalho")
    return _rodar([sys.executable, str(s), *[str(a) for a in (argumentos or [])]], timeout=1800)


# ── Fotos de banco e imagens por IA (o Atlas escolhe a fonte viável no momento) ──
@mcp.tool()
def fontes_de_imagem() -> str:
    """Quais fontes de imagem estão prontas agora (bancos de fotos Pexels/Unsplash e IA Gemini/OpenAI),
    as que estão em pausa e por quê, e quantas imagens por IA já foram geradas no mês (há um teto)."""
    import json
    from haizen.producao import imagens
    return json.dumps(imagens.situacao(), ensure_ascii=False, indent=1)


@mcp.tool()
def buscar_fotos(busca: str, pasta: str = "fontes/fotos", orientacao: str = "vertical", quantidade: int = 6) -> str:
    """Fotos REAIS de banco para COMPOR a cena (não são referência de design: para isso use `referencias`). Só quando
    o cliente não tem a foto e a cena conta o assunto do pedido: decoração de Natal, mala aberta, praia, loja. Parede,
    sombra, textura e fundo abstrato são recusados. No máximo 3 buscas por trabalho. Busque em inglês e com palavras concretas ("christmas ornaments dark
    green background bokeh lights flat lay"). orientacao: vertical, horizontal ou quadrada. Baixa as melhores
    em `pasta` e grava os créditos em creditos.txt. Monte uma `prancha` e escolha antes de usar. Grátis."""
    import json
    from haizen.producao import foco, imagens
    recusa = foco.foto_permitida(busca, _pasta())
    if recusa:
        return recusa
    try:
        r = imagens.buscar_fotos(busca, _dentro(pasta), orientacao, min(quantidade, 6))
    except imagens.SemFonte as e:
        return f"ERRO: {e}"
    return json.dumps(r, ensure_ascii=False, indent=1)


@mcp.tool()
def gerar_imagem(descricao: str, saida: str, largura: int = 1080, altura: int = 1350, fonte: str = "auto",
                 referencias: list[str] | None = None, sem_texto: bool = True, estilo: str = "foto") -> str:
    """Gera uma imagem por IA (com fonte="auto" o Atlas usa a que estiver disponível: Cloudflare grátis, depois
    Gemini/OpenAI). estilo: "foto" (padrão), "3d" (personagens, cenas e objetos 3D de acabamento premium) ou
    "ilustracao". Use para fundos, cenários, ambientação, texturas, objetos e
    composições que o banco de fotos não tem. Descreva em inglês como um diretor de fotografia: assunto,
    composição, ONDE fica o espaço vazio para o texto ("large empty dark area in the center for text"),
    luz, lente, profundidade de campo, paleta (cores da marca). Sem texto na imagem (sem_texto=True):
    títulos, logo e preços vão no HTML. referencias: até 4 imagens da pasta que a nova deve
    seguir (MESMO personagem, mesmo cenário, mesmo produto): é o que mantém a série consistente; diga no texto
    "the exact same character as image 0". As cotas são limitadas: gere uma, ABRA e só gere de novo se estiver
    errada (no máximo 3 por imagem final). Nunca para fingir produto, prato, loja, equipe ou cliente."""
    import json
    from haizen.producao import imagens
    destino = _dentro(saida)
    if destino.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
        destino = destino.with_suffix(".png")
    try:
        r = imagens.gerar(descricao, destino, largura, altura, fonte,
                          [_dentro(x, gravar=False) for x in (referencias or [])], sem_texto, estilo)
    except imagens.SemFonte as e:
        return f"ERRO: {e}"
    return json.dumps(r, ensure_ascii=False)


# ── Canva (a conta Pro da HAIZEN, pelo servidor MCP oficial do Canva) ──
@mcp.tool()
def canva_ferramentas() -> str:
    """O que dá para fazer no Canva da HAIZEN agora: lista as ferramentas do Canva (nome, para que serve e
    parâmetros). Se o Canva não estiver conectado, diz isso: siga sem ele e avise em Pendências."""
    import json
    from haizen import canva
    try:
        return json.dumps(canva.ferramentas(), ensure_ascii=False)[:60000]
    except canva.ErroCanva as e:
        return f"ERRO: {e}"


@mcp.tool()
def canva_usar(ferramenta: str, argumentos: dict | None = None) -> str:
    """Chama uma ferramenta do Canva (veja canva_ferramentas): generate-design, create-design-from-candidate,
    start-editing-transaction, perform-editing-operations, commit-editing-transaction, upload-asset-from-url,
    export-design, search-designs, list-brand-kits etc. Tudo fica na conta Canva da HAIZEN. generate-design
    gasta créditos de IA do Canva: gere com um pedido completo e escolha entre os candidatos antes de gerar de novo."""
    import json
    from haizen import canva
    try:
        r = canva.usar(ferramenta, argumentos or {})
    except canva.ErroCanva as e:
        return f"ERRO: {e}"
    return json.dumps(r, ensure_ascii=False)[:60000]


@mcp.tool()
def canva_link_publico(arquivo: str) -> str:
    """Link público temporário (30 min) para o Canva buscar um arquivo da pasta do trabalho ou do cliente
    (foto real, logo) com upload-asset-from-url. Use o asset_id que o Canva devolver nas edições."""
    from haizen import canva
    try:
        return canva.link_publico(_dentro(arquivo, gravar=False))
    except (canva.ErroCanva, ValueError) as e:
        return f"ERRO: {e}"


@mcp.tool()
def canva_baixar(url: str, saida: str) -> str:
    """Baixa para a pasta do trabalho o arquivo que export-design devolveu (PNG, JPG, PDF, MP4). Os links do
    Canva vencem rápido: baixe logo depois de exportar e ABRA o arquivo para conferir."""
    import json
    from haizen import canva
    try:
        return json.dumps(canva.baixar(url, _dentro(saida)), ensure_ascii=False)
    except (canva.ErroCanva, ValueError) as e:
        return f"ERRO: {e}"


if __name__ == "__main__":
    mcp.run()

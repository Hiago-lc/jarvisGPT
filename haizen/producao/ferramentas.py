"""Ferramentas que os agentes da HAIZEN usam para produzir arquivos de verdade.

Uso (o agente chama pelo terminal, de dentro da pasta do trabalho):

    python ferramentas.py verificar
    python ferramentas.py inventario "G:/Meu Drive/CLIENTES/10 - KHOTZ"
    python ferramentas.py cores "logo.png"
    python ferramentas.py render peca.html peca.png --largura 1080 --altura 1440
    python ferramentas.py render proposta.html proposta.pdf --largura 794 --altura 1123   (A4)
    python ferramentas.py animar anima.html video.mp4 --largura 1080 --altura 1920 --segundos 8 [--musica m.mp3]
    python ferramentas.py video saida.mp4 --entradas a.png b.mp4 c.jpg --largura 1080 --altura 1920
                                [--dur-imagem 3] [--max-clipe 5] [--musica m.mp3]
    python ferramentas.py narrar roteiro.txt narracao.mp3 [--voz pt-BR-AntonioNeural] [--velocidade +5%]
    python ferramentas.py mixar video.mp4 final.mp4 [--narracao narracao.mp3] [--musica trilha.mp3]
                                [--volume-musica 0.18] [--estender]
    python ferramentas.py trilhas [--clima animada]

Tudo roda neste PC: o navegador escondido (Playwright) desenha o HTML no tamanho
exato e o ffmpeg monta os vídeos. Nada é enviado para fora.
"""
from __future__ import annotations

import argparse
import json
import re
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

IMAGENS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".heic", ".svg"}
VIDEOS = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi"}
AUDIOS = {".mp3", ".wav", ".m4a", ".aac", ".ogg"}
FONTES = {".ttf", ".otf", ".woff", ".woff2"}
FONTES_TRABALHO = {".psd", ".ai", ".prproj", ".aep", ".fig", ".xd", ".cdr", ".indd"}
DOCS = {".pdf", ".docx", ".xlsx", ".csv", ".txt", ".md", ".pptx"}
IGNORAR = {"desktop.ini", "thumbs.db", ".ds_store"}


# ── utilidades ───────────────────────────────────────────────────────────────
def _ffmpeg_achado() -> str:
    achado = shutil.which("ffmpeg")
    if achado:
        return achado
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001
        return ""


def ffmpeg() -> str:
    """O ffmpeg do PATH ou o do pacote imageio-ffmpeg. Se faltar, instala o pacote
    (está no requirements do Atlas) uma vez e tenta de novo."""
    achado = _ffmpeg_achado()
    if achado:
        return achado
    try:
        subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "imageio-ffmpeg"], stdin=subprocess.DEVNULL,
                       capture_output=True, timeout=600)
        import importlib
        importlib.invalidate_caches()
    except Exception:  # noqa: BLE001
        pass
    achado = _ffmpeg_achado()
    if achado:
        return achado
    sys.exit("ERRO: o ffmpeg não está instalado. Rode instalar-producao.bat (na pasta do Atlas) "
             "ou: python -m pip install imageio-ffmpeg")


def _duracao(caminho: Path) -> float | None:
    try:
        r = subprocess.run([ffmpeg(), "-i", str(caminho)], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                           encoding="utf-8", errors="replace", timeout=30)
    except Exception:  # noqa: BLE001
        return None
    import re
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", r.stderr or "")
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else None


def _navegador(p):
    """Chrome ou Edge instalados; senão o Chromium do Playwright."""
    for canal in ("chrome", "msedge", None):
        try:
            return p.chromium.launch(**({"channel": canal} if canal else {}))
        except Exception:  # noqa: BLE001
            continue
    sys.exit("ERRO: nenhum navegador disponível. Rode: python -m playwright install chromium")


def _abrir(page, html: Path, largura: int, altura: int, animacao: bool = False):
    page.set_viewport_size({"width": largura, "height": altura})
    if animacao:
        page.add_init_script(_PREPARO_JS)
    page.goto(html.resolve().as_uri(), wait_until="load")
    if animacao:
        # Clipes de vídeo carregados antes de começar (o relógio da página está parado: espera aqui fora).
        page.evaluate("() => document.querySelectorAll('video').forEach(v => { v.muted = true; v.preload = 'auto'; v.load && v.readyState < 1 && v.load(); })")
        _esperar_pagina(page, "() => [...document.querySelectorAll('video')].every(v => v.readyState >= 2 || v.error)", 20)


def _esperar_pagina(page, condicao: str, segundos: float) -> bool:
    """Espera uma condição da página no tempo real (os timers da página estão no relógio virtual)."""
    import time
    fim = time.time() + segundos
    while time.time() < fim:
        try:
            if page.evaluate(condicao):
                return True
        except Exception:  # noqa: BLE001
            return False
        time.sleep(0.01)
    return False


def _posicionar(page, t: float, com_video: bool = True) -> None:
    """Põe a página no instante t (ms) e espera os clipes de vídeo chegarem ao quadro."""
    if page.evaluate(f"t => ({_TEMPO_JS})(t, {'true' if com_video else 'false'})", t):
        _esperar_pagina(page, "() => !window.__seeks", 5)
        if not _esperar_pagina(page, "() => !window.__pintar", 0.6):
            page.evaluate("() => { window.__pintar = 0; }")   # navegador sem o aviso de quadro pintado
    page.evaluate("async () => { if (document.fonts) await document.fonts.ready; }")
    # Imagens grandes do Drive podem demorar: espera todas carregarem.
    page.evaluate("""async () => { await Promise.all([...document.images].map(i => i.complete ? 0 :
        new Promise(r => { i.onload = i.onerror = r; }))); }""")


# ── comandos ─────────────────────────────────────────────────────────────────
def verificar(_a) -> None:
    linhas = [f"python: {sys.executable}"]
    try:
        from PIL import Image  # noqa: F401
        linhas.append("pillow: ok")
    except Exception as e:  # noqa: BLE001
        linhas.append(f"pillow: FALTA ({e})")
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = _navegador(p)
            linhas.append(f"navegador: ok ({b.version})")
            b.close()
    except SystemExit as e:
        linhas.append(str(e))
    except Exception as e:  # noqa: BLE001
        linhas.append(f"playwright: FALTA ({e})")
    achado = shutil.which("ffmpeg")
    if not achado:
        try:
            import imageio_ffmpeg
            achado = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:  # noqa: BLE001
            achado = ""
    linhas.append(f"ffmpeg: {achado or 'FALTA (rode instalar-producao.bat)'}")
    if _eleven_chave():
        linhas.append("narração: ElevenLabs (chave configurada)")
    try:
        import edge_tts  # noqa: F401
        linhas.append("narração simples (edge-tts): ok")
    except Exception:  # noqa: BLE001
        linhas.append("narração (edge-tts): instala sozinho no primeiro uso")
    t = pasta_trilhas()
    linhas.append(f"trilhas: {t} ({len(_lista_trilhas(t))} músicas)" if t else "trilhas: pasta não encontrada")
    print("\n".join(linhas))


def inventario(a) -> None:
    """O material do cliente: logos, fontes, fotos, vídeos, arquivos de trabalho."""
    raiz = Path(a.pasta)
    if not raiz.is_dir():
        sys.exit(f"ERRO: pasta não encontrada: {raiz}")
    grupos: dict[str, list] = {"logos": [], "fontes": [], "imagens": [], "videos": [], "audios": [],
                               "arquivos_de_trabalho": [], "documentos": []}
    arquivos = []
    for dirpath, dirnames, filenames in os.walk(raiz):
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and "JARVIS - para revisar" not in d]
        for nome in filenames:
            if nome.lower() in IGNORAR or nome.startswith("~$"):
                continue
            arquivos.append(Path(dirpath) / nome)
    arquivos.sort(key=lambda f: f.stat().st_mtime if f.exists() else 0, reverse=True)
    try:
        from PIL import Image
    except Exception:  # noqa: BLE001
        Image = None
    for f in arquivos:
        ext = f.suffix.lower()
        rel = str(f.relative_to(raiz)).replace("\\", "/")
        info = {"arquivo": rel}
        if ext in IMAGENS and Image is not None and ext not in (".svg", ".heic"):
            try:
                with Image.open(f) as im:
                    info["tamanho"] = f"{im.width}x{im.height}"
                    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
                        alfa = im.convert("RGBA").getchannel("A")
                        if alfa.getextrema()[0] < 250:
                            info["fundo_transparente"] = True
            except Exception:  # noqa: BLE001
                pass
        if ("logo" in rel.lower() or "id visual" in rel.lower() or "identidade" in rel.lower()) and (ext in IMAGENS or ext in {".ai", ".pdf", ".eps"}):
            grupos["logos"].append(info)
        elif ext in FONTES:
            grupos["fontes"].append(info)
        elif ext in IMAGENS:
            grupos["imagens"].append(info)
        elif ext in VIDEOS:
            grupos["videos"].append(info)
        elif ext in AUDIOS:
            grupos["audios"].append(info)
        elif ext in FONTES_TRABALHO:
            grupos["arquivos_de_trabalho"].append(info)
        elif ext in DOCS:
            grupos["documentos"].append(info)
    limite = a.max
    saida = {"pasta": str(raiz), "total_arquivos": len(arquivos)}
    for k, v in grupos.items():
        saida[k] = v[:limite]
        if len(v) > limite:
            saida[k + "_omitidos"] = len(v) - limite
    print(json.dumps(saida, ensure_ascii=False, indent=1))


def cores(a) -> None:
    """As cores principais de uma imagem (logo, peça antiga), em hexadecimal."""
    from PIL import Image
    with Image.open(a.imagem) as im:
        im = im.convert("RGBA")
        im.thumbnail((300, 300))
        dados = im.get_flattened_data() if hasattr(im, "get_flattened_data") else im.getdata()
        pixels = [p[:3] for p in dados if p[3] > 200]
    if not pixels:
        sys.exit("ERRO: a imagem não tem pixels visíveis")
    base = Image.new("RGB", (len(pixels), 1))
    base.putdata(pixels)
    pal = base.quantize(colors=max(2, a.n + 2), method=Image.Quantize.MEDIANCUT)
    contagem = sorted(pal.getcolors(), reverse=True)
    paleta = pal.getpalette()
    total = sum(c for c, _ in contagem)
    for c, i in contagem[:a.n]:
        r, g, b = paleta[i * 3:i * 3 + 3]
        print(f"#{r:02X}{g:02X}{b:02X}  {100 * c / total:4.1f}%")


# Medidas objetivas da composição de uma peça estática (post, banner, story). O olho do agente se
# acostuma com a própria peça; números não: quantos blocos disputam atenção, se existe UM herói,
# quantas fontes e efeitos, se os textos seguem uma grade e se há coisa cortada pela borda.
_COMPOSICAO_JS = r"""([W, H]) => {
  const visivel = el => { let o = 1; for (let e = el; e && e !== document.documentElement; e = e.parentElement) {
      const cs = getComputedStyle(e); if (cs.display === 'none' || cs.visibility === 'hidden') return 0;
      o *= parseFloat(cs.opacity || '1'); } return o; };
  const proprio = el => [...el.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent).join('').trim();
  const cls = el => (typeof el.className === 'string' ? el.className : (el.className && el.className.baseVal) || '');
  const decor = el => /(^|\s)(foto|fundo|bg|veu|grao|textura|guias|decor|confete|particula)/i.test(cls(el));
  const textos = [];
  for (const el of document.body.querySelectorAll('*')) {
    if (!proprio(el) || visivel(el) < 0.3) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 4 || r.height < 4 || r.right <= 0 || r.bottom <= 0 || r.left >= W || r.top >= H) continue;
    const cs = getComputedStyle(el);
    textos.push({ el, r, cs, tam: parseFloat(cs.fontSize) || 0, txt: el.textContent.trim().replace(/\s+/g, ' ').slice(0, 30) });
  }
  // Bloco = o texto agrupado pelo elemento "de layout" mais próximo (um parágrafo com <b> dentro é um bloco só).
  const blocoDe = el => { for (let a = el; a && a !== document.body; a = a.parentElement) {
      const d = getComputedStyle(a).display; if (!/inline/.test(d)) return a; } return el; };
  const blocos = new Map();
  for (const t of textos) { const b = blocoDe(t.el); if (!blocos.has(b)) blocos.set(b, []); blocos.get(b).push(t); }
  const lista = [...blocos.entries()].map(([b, ts]) => ({ r: b.getBoundingClientRect(), tam: Math.max(...ts.map(t => t.tam)),
      txt: b.textContent.trim().replace(/\s+/g, ' ').slice(0, 40) })).filter(b => b.tam >= W * 0.012);
  const porTam = [...lista].sort((a, b) => b.tam - a.tam);
  const familias = new Set(textos.map(t => t.cs.fontFamily.split(',')[0].replace(/["']/g, '').trim().toLowerCase()));
  const efeitos = new Set();
  for (const t of textos) {
    const cs = t.cs;
    if ((cs.webkitBackgroundClip || cs.backgroundClip || '').includes('text')) efeitos.add('texto com gradiente/metal');
    const sombras = (cs.textShadow && cs.textShadow !== 'none') ? cs.textShadow.split(/,(?![^(]*\))/).length : 0;
    if (sombras >= 3) efeitos.add('texto 3D / sombras empilhadas');
    else if (sombras) efeitos.add('sombra em texto');
    if (parseFloat(cs.webkitTextStrokeWidth || '0') > 0) efeitos.add('contorno em texto');
    if (cs.transform && cs.transform !== 'none' && t.tam >= W * 0.03) {
      const m = cs.transform.match(/matrix\(([^)]+)\)/); if (m) { const [a, b] = m[1].split(',').map(Number);
        if (Math.abs(Math.atan2(b, a)) > 0.03) efeitos.add('texto inclinado'); } }
  }
  // Grade: bordas esquerdas / centros / direitas dos blocos; um eixo = blocos alinhados a ±1% da largura.
  const eixos = vals => { const v = [...vals].sort((a, b) => a - b), g = []; for (const x of v) {
      if (!g.length || x - g[g.length - 1] > W * 0.01) g.push(x); } return g.length; };
  const tol = W * 0.01;
  const alinhado = b => lista.filter(o => o !== b).some(o => Math.abs(o.r.left - b.r.left) < tol ||
      Math.abs(o.r.right - b.r.right) < tol || Math.abs((o.r.left + o.r.right) / 2 - (b.r.left + b.r.right) / 2) < tol ||
      (Math.abs(o.tam - b.tam) < 1 && Math.abs(o.r.top - b.r.top) < tol));   // etiquetas na mesma linha também são grade
  const soltos = lista.filter(b => !alinhado(b)).map(b => b.txt);
  const margem = Math.min(W, H) * 0.045;
  const colados = lista.filter(b => b.r.left < margem || b.r.top < margem || W - b.r.right < margem || H - b.r.bottom < margem).map(b => b.txt);
  // Letra que some no celular (só em peça de rede social; um rodapé legal sozinho passa).
  const social = W <= 1300 && H >= W * 0.8;
  const miudos = !social ? [] : [...blocos.entries()].filter(([b, ts]) => Math.max(...ts.map(t => t.tam)) < W * 0.022 && !decor(b)
      && b.textContent.trim().length > 2).map(([b, ts]) => `${b.textContent.trim().replace(/\s+/g, ' ').slice(0, 30)} (${Math.round(Math.max(...ts.map(t => t.tam)))}px)`);
  let cortados = 0;
  for (const el of document.body.querySelectorAll('img, svg, div, span, i')) {
    if (el.closest('svg') && el.tagName !== 'svg') continue;
    const r = el.getBoundingClientRect();
    if (r.width < W * 0.04 || r.height < H * 0.03 || (r.width >= W * 0.9 && r.height >= H * 0.9) || decor(el) || visivel(el) < 0.3) continue;
    const fora = r.left < -2 || r.top < -2 || r.right > W + 2 || r.bottom > H + 2;
    const dentro = r.right > 0 && r.bottom > 0 && r.left < W && r.top < H;
    if (fora && dentro && getComputedStyle(el).position !== 'static') cortados++;
  }
  return { blocos: lista.length, herois: porTam.slice(0, 3).map(b => ({ txt: b.txt, tam: Math.round(b.tam) })),
           razao_heroi: porTam.length > 1 ? +(porTam[0].tam / porTam[1].tam).toFixed(2) : 9,
           niveis: eixos(lista.map(b => b.tam * W / 100)), familias: [...familias], efeitos: [...efeitos],
           soltos, colados, cortados, miudos };
}"""


# O que cada linguagem visual permite. Selo, script e letra com volume são defeito numa peça minimalista e são o
# próprio estilo numa peça produzida: medir as duas com a mesma régua esvaziava as peças de turismo e promoção.
LIMITES = {
    "premium": {"blocos": 8, "heroi": 1.5, "familias": 2, "efeitos": 1, "soltos": 2, "cortados": 3, "volume": False},
    "produzida": {"blocos": 16, "heroi": 1.25, "familias": 3, "efeitos": 4, "soltos": 4, "cortados": 6, "volume": True},
    "3d": {"blocos": 20, "heroi": 1.25, "familias": 3, "efeitos": 3, "soltos": 4, "cortados": 6, "volume": True},
}


def linguagem_da_peca(pasta: Path) -> str:
    """A linguagem que o agente escolheu, na linha "Linguagem: ..." do fontes/direcao.md ("" = não escreveu)."""
    for f in (pasta / "fontes" / "direcao.md", pasta / "direcao.md", pasta.parent / "direcao.md",
              pasta.parent / "fontes" / "direcao.md"):
        try:
            texto = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        m = re.search(r"(?im)^[\s>#*\-\d.]*linguagem[\s*]*:[\s*]*([^\n]+)", texto)
        if m:
            v = m.group(1).lower()
            achados = [(v.find(k), nome) for k, nome in (("3d", "3d"), ("produzid", "produzida"), ("premium", "premium"),
                                                         ("minimalis", "premium"), ("editorial", "premium")) if k in v]
            return min(achados)[1] if achados else ""
    return ""


def avisos_de_composicao(m: dict, linguagem: str = "premium") -> list[str]:
    """Traduz as medidas em problemas de composição (vazio = a peça passou nas regras objetivas)."""
    av = []
    if not m:
        return av
    lim = LIMITES.get(linguagem) or LIMITES["premium"]
    if m.get("blocos", 0) > lim["blocos"]:
        av.append(f"{m['blocos']} blocos de texto disputando atenção (o limite nesta linguagem é {lim['blocos']}): corte ou "
                  "junte informações — o que não decide a compra vai para a legenda do post.")
    if m.get("blocos", 0) > 1 and m.get("razao_heroi", 9) < lim["heroi"]:
        h = m.get("herois") or [{}, {}]
        av.append(f"sem um herói claro: \"{h[0].get('txt', '')}\" ({h[0].get('tam')}px) e \"{h[1].get('txt', '')}\" "
                  f"({h[1].get('tam')}px) têm quase o mesmo peso. Escolha UM dominante e reduza o outro (≥1,6x de diferença).")
    if len(m.get("familias") or []) > lim["familias"]:
        av.append(f"{len(m['familias'])} famílias de fonte ({', '.join(m['familias'])}): use no máximo {lim['familias']}.")
    if len(m.get("efeitos") or []) > lim["efeitos"]:
        av.append(f"efeitos demais no texto ({', '.join(m['efeitos'])}): fique com no máximo {lim['efeitos']}, ou nenhum.")
    if not lim["volume"] and ("texto 3D / sombras empilhadas" in (m.get("efeitos") or []) or "texto com gradiente/metal" in (m.get("efeitos") or [])):
        av.append("letra 3D/metalizada envelhece a peça e briga com a foto: prefira cor sólida, peso e escala.")
    if len(m.get("soltos") or []) >= lim["soltos"]:
        av.append("blocos fora da grade (não alinham com nenhum outro): " + "; ".join(f'"{t}"' for t in m["soltos"][:4])
                  + ". Defina 1–2 eixos (ex.: margem esquerda e centro) e alinhe tudo a eles.")
    if m.get("colados"):
        av.append("texto colado na borda (margem < 4,5%): " + "; ".join(f'"{t}"' for t in m["colados"][:3]))
    if len(m.get("miudos") or []) >= 2:
        av.append("letra miúda, ilegível no celular: " + "; ".join(m["miudos"][:5]) + ". Aumente para 24 px ou mais (em 1080 de largura) ou corte o texto.")
    if m.get("cortados", 0) >= lim["cortados"]:
        av.append(f"{m['cortados']} elementos cortados pela borda: sangrar 1 elemento é intenção; vários é bagunça.")
    return av


def render(a) -> None:
    """HTML -> PNG/JPG (tamanho exato) ou PDF."""
    from playwright.sync_api import sync_playwright
    html, saida = Path(a.html), Path(a.saida)
    if not html.is_file():
        sys.exit(f"ERRO: não achei {html}")
    saida.parent.mkdir(parents=True, exist_ok=True)
    raster = saida.suffix.lower() != ".pdf"
    # Documento em PDF com proporção de A4 (ex.: 1240x1754) vira A4 de verdade: a página era gerada com
    # 1240 px de largura enquanto o texto, medido em mm, ocupava só 794 px dela → margem branca enorme.
    proporcao = max(a.largura, a.altura) / max(1, min(a.largura, a.altura))
    documento_a4 = not raster and abs(proporcao - 1.414) < 0.06
    paisagem = a.largura > a.altura
    if documento_a4:
        a.largura, a.altura = (1123, 794) if paisagem else (794, 1123)
    # Supersampling: desenha em 2x e reduz com filtro bom. Texto, bordas e fotos saem mais nítidos que
    # a captura direta (no servidor, sem placa de vídeo, a captura em 1x serrilha e amolece).
    supersample = raster and a.escala == 1 and not a.pagina_inteira
    with sync_playwright() as p:
        b = _navegador(p)
        ctx = b.new_context(device_scale_factor=2 if supersample else a.escala)
        page = ctx.new_page()
        _abrir(page, html, a.largura, a.altura)
        # A imagem final é o estado de chegada: animações de entrada terminadas.
        page.evaluate("""() => { document.getAnimations().forEach(x => { try { x.finish(); } catch (e) {} });
            const tl = window.timeline || window.tl; if (tl && tl.progress) tl.progress(1); }""")
        if saida.suffix.lower() == ".pdf":
            page.emulate_media(media="print")
            aviso = ""
            if documento_a4:
                # Sem @page no HTML, margem padrão de documento; com @page, vale a do HTML.
                tem_page = page.evaluate("""() => [...document.styleSheets].some(s => { try {
                    return [...s.cssRules].some(r => r.type === 6); } catch (e) { return false; } })""")
                if not tem_page:
                    page.add_style_tag(content="@page { size: A4%s; margin: 16mm 16mm 18mm; }"
                                       % (" landscape" if paisagem else ""))
                uso = page.evaluate("""(W) => { let max = 0, min = W;
                    for (const el of document.body.querySelectorAll('p, li, td, th, h1, h2, h3, h4, table, img')) {
                      const r = el.getBoundingClientRect(); if (r.width < 20) continue;
                      max = Math.max(max, r.right); min = Math.min(min, r.left); }
                    return (max - min) / W; }""", a.largura)
                if uso and uso < 0.72:
                    aviso = (f"\nCONFERIR: o conteúdo ocupa só {uso:.0%} da largura da página (sobra margem branca). "
                             "Tire max-width/padding do body ou do container e deixe a margem só no @page.")
                page.pdf(path=str(saida), format="A4", landscape=paisagem, prefer_css_page_size=True,
                         print_background=True, margin={"top": "16mm", "bottom": "18mm", "left": "16mm", "right": "16mm"})
            else:
                page.pdf(path=str(saida), width=f"{a.largura}px", height=f"{a.altura}px",
                         print_background=True, margin={"top": "0", "bottom": "0", "left": "0", "right": "0"})
            if aviso:
                print(aviso.strip())
        else:
            tipo = "jpeg" if saida.suffix.lower() in (".jpg", ".jpeg") else "png"
            clip = None if a.pagina_inteira else {"x": 0, "y": 0, "width": a.largura, "height": a.altura}
            if supersample:
                import io
                from PIL import Image
                im = Image.open(io.BytesIO(page.screenshot(type="png", clip=clip)))
                im = im.convert("RGB").resize((a.largura, a.altura), Image.LANCZOS)
                if tipo == "jpeg":
                    im.save(saida, quality=95, subsampling=0, optimize=True)
                else:
                    im.save(saida, optimize=True)
            else:
                extra = {"quality": 95} if tipo == "jpeg" else {}
                page.screenshot(path=str(saida), type=tipo, full_page=a.pagina_inteira, clip=clip, **extra)
            if not a.pagina_inteira:
                _conferir_composicao(page, saida, a.largura, a.altura)
        b.close()
    print(f"OK {saida} ({a.largura}x{a.altura}{' x' + str(a.escala) if a.escala != 1 else ''})")


def _conferir_composicao(page, saida: Path, largura: int, altura: int) -> None:
    """Mede a composição, guarda as medidas ao lado (a checagem de qualidade lê) e avisa o agente."""
    try:
        m = page.evaluate(_COMPOSICAO_JS, [largura, altura])
    except Exception:  # noqa: BLE001 - medir nunca impede a imagem
        return
    m["linguagem"] = linguagem_da_peca(saida.parent) or "premium"
    av = avisos_de_composicao(m, m["linguagem"])
    m["avisos"] = av
    try:
        pasta = saida.parent / "fontes" / "medidas"
        if saida.parent.name == "fontes" or "fontes" in saida.parent.parts:
            pasta = saida.parent / "medidas"
        pasta.mkdir(parents=True, exist_ok=True)
        (pasta / f"{saida.stem}.json").write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass
    if av:
        print("CONFERIR - composição (corrija no HTML e gere de novo antes de entregar):")
        for x in av:
            print(f"  - {x}")


# Controla o relógio de tudo o que anima na página: CSS/Web Animations, GSAP
# (window.timeline, ou a linha do tempo global), Lottie e uma função window.quadro(ms).
# Antes da página carregar: sorteios sempre iguais (Math.random com semente fixa: os navegadores que
# gravam trechos em paralelo montam as mesmas cenas) e os <video> nunca tocam sozinhos: o play() e o
# currentTime do script só marcam de onde e quando o clipe começa; quem posiciona o quadro é _TEMPO_JS.
_PREPARO_JS = """(() => {
  let semente = 20251201;
  Math.random = () => { semente = (semente * 1664525 + 1013904223) >>> 0; return semente / 4294967296; };
  window.__tVirtual = 0;
  const M = HTMLMediaElement.prototype;
  const ct = Object.getOwnPropertyDescriptor(M, 'currentTime');
  window.__ctOriginal = ct;
  M.play = function () { if (this.__tocando !== true) { this.__tocando = true; this.__inicio = window.__tVirtual;
      this.__base = this.__base || 0; } return Promise.resolve(); };
  M.pause = function () { if (this.__tocando) { this.__base = (this.__base || 0) +
      (window.__tVirtual - this.__inicio) / 1000 * (this.playbackRate || 1); } this.__tocando = false; };
  Object.defineProperty(M, 'currentTime', { configurable: true,
    get() { return ct.get.call(this); },
    set(v) { this.__base = Number(v) || 0; this.__inicio = window.__tVirtual; ct.set.call(this, v); } });
})();"""

_TEMPO_JS = """(t, comVideo = true) => {
  window.__tVirtual = t;
  // Cada animação CSS anda no tempo dela: as que já existiam no início contam de 0; as que surgem
  // depois (classe posta por script) contam do quadro em que apareceram. Sem isso, um objeto que
  // entra aos 3 s pulava direto para o fim da animação ou "piscava".
  const nasc = window.__nascAnim || (window.__nascAnim = new WeakMap());
  const primeiro = window.__tAnterior === undefined;
  document.getAnimations().forEach(x => { try {
    if (!nasc.has(x)) nasc.set(x, primeiro ? 0 : t);
    x.pause(); x.currentTime = Math.max(0, t - nasc.get(x));
  } catch (e) {} });
  window.__tAnterior = t;
  const s = t / 1000;
  const tl = window.timeline || window.tl;
  if (tl && tl.seek) { tl.pause(); tl.seek(s, false); }
  else if (window.gsap && window.gsap.globalTimeline) {
    const g = window.gsap.globalTimeline;
    if (window.__inicioGsap === undefined) { window.__inicioGsap = g.time(); g.pause(); }
    g.time(window.__inicioGsap + s, false);
  }
  if (window.lottie && window.lottie.goToAndStop) { try { window.lottie.goToAndStop(t, false); } catch (e) {} }
  if (window.quadro) window.quadro(t);
  // Clipes de vídeo dentro do HTML: cada um no quadro certo do tempo virtual (antes tocavam no tempo real
  // e, num servidor lento ou com trechos em paralelo, as cenas pulavam).
  const ct = window.__ctOriginal;
  window.__seeks = window.__seeks || 0;
  const videos = [...document.querySelectorAll('video')];
  for (const v of videos) {
    if (v.__tocando === undefined) {                      // autoplay conta como play no 1º quadro em que aparece
      // o ponto de partida que o script definiu (currentTime = 12) vale: antes era zerado aqui e o clipe
      // começava do início, com a boca fora da fala.
      v.__tocando = v.autoplay || v.hasAttribute('autoplay'); v.__inicio = t; v.__base = v.__base || 0;
    }
  }
  // Clipe com quadros em arquivo (preparados pelo render): o <video> fica vazio e o quadro certo é
  // pintado como fundo dele, com o mesmo enquadramento (object-fit/position viram background-size/position).
  const mapa = window.__quadrosClipe || {};
  const fonte = v => v.getAttribute('src') || ((v.querySelector('source') || {}).getAttribute || (() => ''))
      .call(v.querySelector('source'), 'src') || '';
  for (const v of videos) {
    if (v.__quadros !== undefined) continue;
    const f = fonte(v); const info = mapa[f] || mapa[v.currentSrc] || null;
    v.__quadros = info;
    if (!info) continue;
    const cs = getComputedStyle(v);
    const ajuste = { cover: 'cover', contain: 'contain', fill: '100% 100%', none: 'auto', 'scale-down': 'contain' };
    v.style.backgroundSize = ajuste[cs.objectFit] || 'contain';
    v.style.backgroundPosition = cs.objectPosition || '50% 50%';
    v.style.backgroundRepeat = 'no-repeat';
    v.removeAttribute('src'); v.querySelectorAll('source').forEach(x => x.remove());
    try { v.load(); } catch (e) {}
  }
  if (!comVideo) return 0;
  for (const v of videos) {
    if (v.__quadros) {
      const q = v.__quadros, dur = q.n / 30;
      let alvo = (v.__base || 0) + (v.__tocando ? (t - v.__inicio) / 1000 * (v.playbackRate || 1) : 0);
      alvo = v.loop ? alvo % dur : Math.min(alvo, dur);
      const n = Math.min(q.n, Math.max(1, Math.floor(alvo * 30 + 1e-6) + 1));
      const url = q.dir + 'f' + String(n).padStart(5, '0') + '.jpg';
      if (v.__quadroAtual === url) continue;
      v.__quadroAtual = url;
      window.__seeks++;
      const img = new Image(); img.src = url;
      const pinta = () => { v.style.backgroundImage = 'url("' + url + '")'; window.__seeks--; };
      (img.decode ? img.decode() : Promise.resolve()).then(pinta, pinta);
      continue;
    }
    const dur = v.duration;
    if (!(dur > 0)) continue;
    let alvo = (v.__base || 0) + (v.__tocando ? (t - v.__inicio) / 1000 * (v.playbackRate || 1) : 0);
    alvo = v.loop ? alvo % dur : Math.min(alvo, Math.max(0, dur - 0.04));
    // Mira o MEIO do quadro do clipe (os clipes vão para o render em 30 fps): na fronteira exata o
    // navegador escolhe ora o quadro de antes, ora o de depois, e a imagem repete e pula.
    alvo = Math.min(Math.floor(alvo * 30 + 1e-6) / 30 + 1 / 60, Math.max(0, dur - 0.02));
    const atual = ct ? ct.get.call(v) : v.currentTime;
    if (Math.abs(atual - alvo) < 0.002) continue;
    window.__seeks++;
    // 'seeked' chega antes do quadro ser pintado: espera também o quadro aparecer (requestVideoFrameCallback),
    // senão a captura pega o quadro anterior e a pessoa no vídeo parece travar.
    const fim = (ev) => { v.removeEventListener('seeked', fim); v.removeEventListener('error', fim); window.__seeks--;
      if (ev && ev.type === 'seeked' && v.requestVideoFrameCallback) {
        window.__pintar = (window.__pintar || 0) + 1;
        v.requestVideoFrameCallback(() => { window.__pintar--; }); } };
    v.addEventListener('seeked', fim); v.addEventListener('error', fim);
    if (ct) ct.set.call(v, alvo); else v.currentTime = alvo;
  }
  return window.__seeks;
}"""


def _ass_tempo(s: float) -> str:
    h, r = divmod(max(0.0, s), 3600)
    m, r = divmod(r, 60)
    return f"{int(h)}:{int(m):02d}:{r:05.2f}"


def _srt_tempo(s: float) -> str:
    ms = int(round(max(0.0, s) * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    seg, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{seg:02d},{ms:03d}"


def _cor_ass(hexa: str) -> str:
    h = (hexa or "#FFD400").lstrip("#")
    if len(h) != 6:
        h = "FFD400"
    return f"&H00{h[4:6]}{h[2:4]}{h[0:2]}&".upper()


def palavras_do_audio(video: Path) -> list[dict]:
    """[{texto, ini, fim}] de cada palavra falada (Whisper local)."""
    from faster_whisper import WhisperModel
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "a.wav"
        subprocess.run([ffmpeg(), "-nostdin", "-y", "-loglevel", "error", "-i", str(video), "-vn", "-ac", "1",
                        "-ar", "16000", str(wav)], check=True, stdin=subprocess.DEVNULL)
        nome = os.environ.get("JARVIS_WHISPER_LEGENDAS", "small")
        modelo = WhisperModel(nome, device="cpu", compute_type="int8")
        segs, _ = modelo.transcribe(str(wav), language="pt", word_timestamps=True, vad_filter=True,
                                    condition_on_previous_text=False)
        return [{"texto": w.word.strip(), "ini": float(w.start), "fim": float(w.end)}
                for sg in segs for w in (sg.words or []) if w.word.strip()]


def agrupar_legenda(palavras: list[dict], por_linha: int, minimo: float = 0.9) -> list[list[dict]]:
    """Blocos de legenda que dão para ler: quebram na pontuação (fim de frase ou vírgula), têm até
    por_linha palavras e ficam pelo menos `minimo` segundos na tela (blocos curtos demais se juntam ao
    seguinte, até por_linha + 2 palavras). Antes eram 3 palavras fixas: piscava rápido demais."""
    grupos: list[list[dict]] = []
    atual: list[dict] = []
    def pontua(w: dict) -> bool:
        return w["texto"].rstrip()[-1:] in ".!?,;:…"

    for i, w in enumerate(palavras):
        atual.append(w)
        dur = atual[-1]["fim"] - atual[0]["ini"]
        prox = palavras[i + 1] if i + 1 < len(palavras) else None
        # a próxima fecha a frase e ainda cabe: espera por ela em vez de cortar a frase no meio
        espera = prox is not None and pontua(prox) and not pontua(w) and len(atual) < por_linha + 1
        if len(atual) >= por_linha + 2 or (pontua(w) and dur >= minimo) or \
                (len(atual) >= por_linha and dur >= minimo and not espera):
            grupos.append(atual)
            atual = []
    if atual:
        # sobra curta no fim: junta se couber; senão fica (a última legenda ganha 0,4 s a mais na tela)
        if grupos and (atual[-1]["fim"] - atual[0]["ini"] < minimo) and len(grupos[-1]) + len(atual) <= por_linha + 2:
            grupos[-1] += atual
        else:
            grupos.append(atual)
    return grupos


def montar_legendas(palavras: list[dict], por_linha: int, largura: int, altura: int, cor: str,
                    fonte: str, margem_baixo: int) -> tuple[str, str]:
    """(ASS com a palavra falada em destaque, SRT simples)."""
    grupos = agrupar_legenda(palavras, por_linha)
    tamanho = max(36, int(largura * 0.068))
    ass = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {largura}", f"PlayResY: {altura}", "WrapStyle: 0", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
        "MarginR, MarginV, Encoding",
        f"Style: Leg,{fonte},{tamanho},&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,"
        f"{max(3, tamanho // 12)},2,2,{int(largura * 0.08)},{int(largura * 0.08)},{margem_baixo},1",
        "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    srt = []
    destaque = _cor_ass(cor)
    for n, g in enumerate(grupos, 1):
        fim_grupo = g[-1]["fim"]
        prox = grupos[n][0]["ini"] if n < len(grupos) else fim_grupo + 0.4
        fim_grupo = min(max(fim_grupo, g[-1]["ini"] + 0.25), prox)
        for i, w in enumerate(g):
            ini = w["ini"]
            fim = g[i + 1]["ini"] if i + 1 < len(g) else fim_grupo
            if fim <= ini:
                continue
            texto = " ".join((f"{{\\c{destaque}}}{x['texto'].upper()}{{\\c&H00FFFFFF&}}" if j == i
                              else x["texto"].upper()) for j, x in enumerate(g))
            ass.append(f"Dialogue: 0,{_ass_tempo(ini)},{_ass_tempo(fim)},Leg,,0,0,0,,{texto}")
        srt += [str(n), f"{_srt_tempo(g[0]['ini'])} --> {_srt_tempo(fim_grupo)}", " ".join(x["texto"] for x in g), ""]
    return "\n".join(ass) + "\n", "\n".join(srt)


def legendar(a) -> None:
    """Legenda queimada no vídeo, palavra a palavra, a partir da fala (Whisper local).
    Grava também o .srt ao lado da saída."""
    video, saida = Path(a.video), Path(a.saida)
    if getattr(a, "palavras", ""):
        # Narração gerada aqui: os tempos exatos vêm do .json da voz (sem Whisper, sem erro de escuta).
        palavras = json.loads(Path(a.palavras).read_text(encoding="utf-8"))
        atraso = float(getattr(a, "atraso", 0) or 0)
        palavras = [{**w, "ini": w["ini"] + atraso, "fim": w["fim"] + atraso} for w in palavras]
    else:
        palavras = palavras_do_audio(video)
    if not palavras:
        sys.exit("ERRO: não encontrei fala no vídeo para legendar")
    largura, altura = _dimensoes(video)
    margem = a.margem if a.margem is not None else int(altura * 0.2)
    ass, srt = montar_legendas(palavras, a.por_linha, largura, altura, a.cor, a.fonte, margem)
    saida.with_suffix(".srt").write_text(srt, encoding="utf-8")
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "leg.ass").write_text(ass, encoding="utf-8")
        r = subprocess.run([ffmpeg(), "-nostdin", "-y", "-loglevel", "error", "-i", str(video.resolve()), "-vf",
                            "ass=leg.ass", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                            "-c:a", "copy", "-movflags", "+faststart", str(saida.resolve())], cwd=tmp,
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace")
        if r.returncode != 0:
            sys.exit(f"ERRO: o ffmpeg não queimou a legenda ({(r.stderr or '')[-300:]}). O .srt ficou em "
                     f"{saida.with_suffix('.srt')}; um ffmpeg completo (winget install Gyan.FFmpeg) resolve.")
    print(f"OK {saida} ({len(palavras)} palavras legendadas; .srt ao lado)")


def _dimensoes(video: Path) -> tuple[int, int]:
    r = subprocess.run([ffmpeg(), "-nostdin", "-i", str(video)], capture_output=True, text=True, errors="replace",
                       stdin=subprocess.DEVNULL)
    import re as _re
    m = _re.search(r"Video:.*?(\d{2,5})x(\d{2,5})", r.stderr or "")
    return (int(m.group(1)), int(m.group(2))) if m else (1080, 1920)


# Conferência automática: elemento parado e cortado pela borda (ou pela caixa onde está), e texto na
# faixa que a interface do Reels/TikTok cobre. Um elemento só conta se está parado (mesma posição 0,2 s
# antes): entradas e saídas pela borda são de propósito.
_CORTES_JS = """([W, H, vertical]) => {
  const out = [];
  const visivel = el => { let o = 1; for (let e = el; e && e !== document.documentElement; e = e.parentElement) {
      const cs = getComputedStyle(e); if (cs.display === 'none' || cs.visibility === 'hidden') return 0;
      o *= parseFloat(cs.opacity || '1'); } return o; };
  const fundo = (el, r) => (r.width >= W * 0.9 && r.height >= H * 0.9) ||
      /(^|\\s)(foto|fundo|bg|veu|grao|textura|guias)/i.test(el.className && el.className.baseVal !== undefined ? el.className.baseVal : el.className || '');
  const temTexto = el => [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
  const nome = el => (el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') +
      (typeof el.className === 'string' && el.className.trim() ? '.' + el.className.trim().split(/\\s+/).slice(0, 2).join('.') : '') +
      (temTexto(el) ? ' "' + el.textContent.trim().slice(0, 40) + '"' : (el.getAttribute('src') ? ' ' + el.getAttribute('src').split('/').pop().slice(0, 40) : '')));
  let i = 0;
  for (const el of document.body.querySelectorAll('*')) {
    i++;
    const tag = el.tagName;
    const midia = ['IMG', 'SVG', 'VIDEO', 'CANVAS'].includes(tag);
    if (!midia && !temTexto(el)) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 4 || r.height < 4 || fundo(el, r) || visivel(el) < 0.15) continue;
    if (r.right <= 0 || r.bottom <= 0 || r.left >= W || r.top >= H) continue;
    const fora = Math.max(0, -r.left) + Math.max(0, r.right - W) + Math.max(0, -r.top) + Math.max(0, r.bottom - H);
    let motivo = fora > 6 ? 'cortado pela borda do vídeo' : '';
    if (!motivo && !midia) {
      for (let a = el.parentElement; a && a !== document.body; a = a.parentElement) {
        const cs = getComputedStyle(a);
        if (cs.overflow !== 'visible' || cs.overflowX !== 'visible' || cs.overflowY !== 'visible') {
          const c = a.getBoundingClientRect();
          if (r.left < c.left - 3 || r.right > c.right + 3 || r.top < c.top - 3 || r.bottom > c.bottom + 3)
            motivo = 'cortado pela caixa onde está'; break;
        }
      }
      if (!motivo && el.scrollWidth > el.clientWidth + 3 && getComputedStyle(el).overflowX !== 'visible')
        motivo = 'texto maior que a própria caixa';
    }
    if (!motivo && !midia && vertical && (r.top < H * 0.13 || r.bottom > H * 0.82))
      motivo = 'texto na faixa coberta pela interface do Reels';
    if (motivo) out.push({ chave: i + ':' + Math.round(r.left) + ',' + Math.round(r.top) + ',' + Math.round(r.width) + ',' + Math.round(r.height),
                           el: nome(el), motivo });
  }
  return out;
}"""


def _render_trecho(args: tuple) -> int:
    """Um processo grava os quadros [ini, fim) da animação. Ele percorre os quadros anteriores sem
    fotografar (rápido) para o relógio virtual e o início de cada animação ficarem iguais."""
    html, tmp, largura, altura, fps, ini, fim = args
    from playwright.sync_api import sync_playwright
    passo = 1000 / fps
    amostra = max(1, round(fps / 5))              # confere cortes 5 vezes por segundo
    antes: dict = {}
    avisos: dict = {}
    with sync_playwright() as p:
        b = _navegador(p)
        page = b.new_page()
        # Relógio virtual: setTimeout, requestAnimationFrame e Date da página só andam quando o quadro
        # anda. Assim a animação sai igual num PC rápido ou num servidor mais lento.
        relogio = True
        try:
            page.clock.install(time=0)
            page.clock.pause_at(1000)
        except Exception:  # noqa: BLE001  (Playwright antigo)
            relogio = False
        _abrir(page, Path(html), largura, altura, animacao=True)
        for i in range(fim):
            t = i * passo
            if relogio and i:
                page.clock.run_for(round(t) - round(t - passo))
            _posicionar(page, t, com_video=i >= ini)   # antes do trecho: só animações (rápido)
            if i >= ini:
                page.screenshot(path=f"{tmp}/q{i:05d}.jpg", type="jpeg", quality=95,
                                clip={"x": 0, "y": 0, "width": largura, "height": altura})
                if i % amostra == 0:
                    try:
                        agora = page.evaluate(_CORTES_JS, [largura, altura, altura / largura > 1.5])
                    except Exception:  # noqa: BLE001
                        agora = []
                    for c in agora:
                        if c["chave"] in antes and c["el"] not in avisos:   # parado: não é entrada/saída
                            avisos[c["el"]] = f"{c['el']}: {c['motivo']} (a partir de {t / 1000:.1f}s)"
                    antes = {c["chave"]: c for c in agora}
        b.close()
    if avisos:
        Path(tmp, f"avisos-{ini:05d}.json").write_text(json.dumps(list(avisos.values()), ensure_ascii=False),
                                                     encoding="utf-8")
    return fim - ini


def _processos_render(total: int) -> int:
    if os.environ.get("HAIZEN_RENDER_PROCESSOS"):
        return max(1, min(int(os.environ["HAIZEN_RENDER_PROCESSOS"]), max(1, total // 10)))
    if total < 90:
        return 1
    return max(1, min(4, (os.cpu_count() or 2) - 1, total // 45))


_CLIPE_RE = re.compile(r"""(["'(])([^"'()<>\n]+?\.(?:mp4|mov|m4v|webm|mkv))(?=["')?#])""", re.I)


def _quadros_do_clipe(origem: Path) -> tuple[Path, int]:
    """Os quadros do clipe em JPG (30 por segundo), num cache local fora do Drive.
    O navegador sem placa de vídeo nem sempre pinta o quadro do <video> antes da captura: ora repete o
    anterior, ora volta um — a pessoa "trava" enquanto a fala segue. Com os quadros em arquivo, cada
    instante do render mostra exatamente o quadro certo."""
    import hashlib
    st = origem.stat()
    chave = hashlib.sha1(f"{origem.resolve()}|{st.st_size}|{st.st_mtime_ns}".encode()).hexdigest()[:16]
    pasta = Path(tempfile.gettempdir()) / "haizen-clipes" / chave
    pronto = pasta / "pronto"
    if not pronto.is_file():
        shutil.rmtree(pasta, ignore_errors=True)
        pasta.mkdir(parents=True, exist_ok=True)
        subprocess.run([ffmpeg(), "-y", "-loglevel", "error", "-i", str(origem), "-map", "0:v:0", "-an",
                        "-vf", "fps=30,scale='min(1080,iw)':-2", "-q:v", "3", str(pasta / "f%05d.jpg")],
                       check=True, stdin=subprocess.DEVNULL)
        pronto.write_text(str(len(list(pasta.glob("f*.jpg")))))
    return pasta, int(pronto.read_text() or 0)


def _html_com_clipes_intra(html: Path) -> Path | None:
    """Cópia do HTML (na mesma pasta, para os caminhos relativos continuarem valendo) com o mapa
    clipe -> pasta de quadros; o _TEMPO_JS pinta o quadro certo no lugar do <video>. None se não há
    clipe local."""
    texto = html.read_text(encoding="utf-8", errors="replace")
    mapa: dict[str, dict] = {}
    from urllib.parse import unquote, urlparse
    for m in _CLIPE_RE.finditer(texto):
        ref = m.group(2).strip()
        if ref in mapa or re.match(r"^[a-z]+://", ref, re.I) and not ref.lower().startswith("file://"):
            continue
        caminho = Path(unquote(urlparse(ref).path)) if ref.lower().startswith("file://") else (html.parent / unquote(ref))
        if not caminho.is_file():
            continue
        try:
            pasta, n = _quadros_do_clipe(caminho)
        except Exception as e:  # noqa: BLE001 - sem os quadros, o <video> segue como antes
            print(f"[aviso] não preparei {caminho.name} para o render: {e}")
            continue
        if n:
            info = {"dir": pasta.resolve().as_uri() + "/", "n": n}
            mapa[ref] = info
            mapa[caminho.resolve().as_uri()] = info
    if not mapa:
        return None
    script = f"<script>window.__quadrosClipe = {json.dumps(mapa)};</script>"
    novo = re.sub(r"(<head[^>]*>)", lambda m: m.group(1) + script, texto, count=1, flags=re.I)
    if novo == texto:
        novo = script + texto
    copia = html.with_name(f".render-{html.stem}.html")
    copia.write_text(novo, encoding="utf-8")
    return copia


def animar(a) -> None:
    """HTML com animações CSS -> MP4, quadro a quadro (sem perder quadros). Em vídeos mais longos,
    vários navegadores gravam trechos em paralelo."""
    original = Path(a.html)
    copia = _html_com_clipes_intra(original) if original.is_file() else None
    try:
        _animar(a, copia or original)
    finally:
        if copia:
            copia.unlink(missing_ok=True)


def _animar(a, html: Path) -> None:
    saida = Path(a.saida)
    total = int(a.segundos * a.fps)
    n = _processos_render(total)
    with tempfile.TemporaryDirectory() as tmp:
        cortes = [round(total * k / n) for k in range(n + 1)]
        trechos = [(str(html.resolve()), tmp, a.largura, a.altura, a.fps, cortes[k], cortes[k + 1]) for k in range(n)]
        if n == 1:
            _render_trecho(trechos[0])
        else:
            import multiprocessing as mp
            with mp.get_context("spawn").Pool(n) as pool:
                pool.map(_render_trecho, trechos)
        cmd = [ffmpeg(), "-y", "-loglevel", "error", "-framerate", str(a.fps), "-i", f"{tmp}/q%05d.jpg"]
        if a.musica:
            cmd += ["-i", a.musica, "-af", f"afade=t=out:st={max(0, a.segundos - 1.5)}:d=1.5", "-shortest"]
        cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "veryfast", "-crf", "20",
                "-movflags", "+faststart", str(saida)]
        subprocess.run(cmd, check=True, stdin=subprocess.DEVNULL)
        avisos: list[str] = []
        for arq in sorted(Path(tmp).glob("avisos-*.json")):
            for x in json.loads(arq.read_text(encoding="utf-8")):
                if x.split(":")[0] not in {y.split(":")[0] for y in avisos}:
                    avisos.append(x)
    print(f"OK {saida} ({a.largura}x{a.altura}, {a.segundos}s{f', {n} trechos em paralelo' if n > 1 else ''})")
    if avisos:
        print("CONFERIR - elementos parados com problema (corrija no HTML e gere de novo antes de entregar):")
        print("\n".join(f"- {x}" for x in avisos[:25]))


def video(a) -> None:
    """Junta imagens e clipes num vídeo no formato pedido (corta para preencher)."""
    saida = Path(a.saida)
    ff = ffmpeg()
    escala = (f"scale={a.largura}:{a.altura}:force_original_aspect_ratio=increase,"
              f"crop={a.largura}:{a.altura},setsar=1,fps=30,format=yuv420p")
    with tempfile.TemporaryDirectory() as tmp:
        partes = []
        for i, entrada in enumerate(a.entradas):
            f = Path(entrada)
            if not f.is_file():
                sys.exit(f"ERRO: não achei {f}")
            parte = Path(tmp) / f"p{i:03d}.mp4"
            if f.suffix.lower() in VIDEOS:
                cmd = [ff, "-y", "-loglevel", "error", "-i", str(f), "-t", str(a.max_clipe), "-an", "-vf", escala]
            else:
                zoom = (f"scale={a.largura * 2}:{a.altura * 2}:force_original_aspect_ratio=increase,"
                        f"crop={a.largura * 2}:{a.altura * 2},zoompan=z='min(zoom+0.0008,1.08)':d={int(a.dur_imagem * 30)}"
                        f":x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={a.largura}x{a.altura}:fps=30,setsar=1,format=yuv420p")
                cmd = [ff, "-y", "-loglevel", "error", "-loop", "1", "-i", str(f), "-t", str(a.dur_imagem),
                       "-vf", zoom if a.zoom else escala]
            subprocess.run(cmd + ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", str(parte)], check=True,
                           stdin=subprocess.DEVNULL)
            partes.append(parte)
        lista = Path(tmp) / "lista.txt"
        lista.write_text("".join(f"file '{p.as_posix()}'\n" for p in partes), encoding="utf-8")
        cmd = [ff, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lista)]
        if a.musica:
            dur = sum(_duracao(p) or 0 for p in partes)
            cmd += ["-i", a.musica, "-af", f"afade=t=out:st={max(0, dur - 1.5)}:d=1.5", "-shortest",
                    "-c:a", "aac", "-b:a", "160k"]
        cmd += ["-c:v", "copy" if not a.musica else "libx264", "-movflags", "+faststart", str(saida)]
        if a.musica:
            cmd[cmd.index("libx264") + 1:cmd.index("libx264") + 1] = ["-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"]
        subprocess.run(cmd, check=True, stdin=subprocess.DEVNULL)
    print(f"OK {saida} ({a.largura}x{a.altura}, {len(partes)} partes)")


# ── narração (voz neural) ─────────────────────────────────────────────────────
VOZES_PADRAO = {"masculina": "pt-BR-AntonioNeural", "feminina": "pt-BR-FranciscaNeural"}


def _edge_tts():
    """O edge-tts (vozes neurais da Microsoft, sem chave). Instala na primeira vez."""
    try:
        import edge_tts
        return edge_tts
    except ImportError:
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "edge-tts"], check=False,
                       stdin=subprocess.DEVNULL, capture_output=True)
        try:
            import edge_tts
            return edge_tts
        except ImportError:
            sys.exit("ERRO: não consegui instalar a voz (pip install edge-tts)")


def _texto_roteiro(entrada: str) -> str:
    p = Path(entrada)
    if len(entrada) < 260 and p.suffix.lower() in {".txt", ".md"} and p.is_file():
        texto = p.read_text(encoding="utf-8")
    else:
        texto = entrada
    # Marcações de roteiro ([CENA 1], (pausa), # títulos) não são lidas em voz alta.
    import re
    linhas = []
    for linha in texto.splitlines():
        if linha.lstrip().startswith("#"):
            continue
        linha = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", linha).strip()
        if linha:
            linhas.append(linha)
    return "\n".join(linhas).strip()


def _tempo_100ns(v) -> float:
    return float(v) / 10_000_000


# ── ElevenLabs (vozes naturais, com a conta da agência) ──────────────────────
ELEVEN_API = "https://api.elevenlabs.io/v1"


def _eleven_chave() -> str:
    return os.environ.get("ELEVENLABS_API_KEY", "").strip()


def _eleven(caminho: str, corpo: dict | None = None, timeout: int = 180):
    import urllib.error
    import urllib.request
    req = urllib.request.Request(f"{ELEVEN_API}{caminho}", method="POST" if corpo is not None else "GET",
                                 data=json.dumps(corpo).encode() if corpo is not None else None,
                                 headers={"xi-api-key": _eleven_chave(), "Content-Type": "application/json",
                                          "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        detalhe = e.read().decode("utf-8", "replace")[:400]
        if "unusual_activity" in detalhe or "detected_unusual" in detalhe:
            sys.exit("ERRO: a ElevenLabs bloqueou o uso pela API desta conta (plano grátis não pode ser usado "
                     f"de servidores). Assine um plano pago. {detalhe}")
        if "missing_permissions" in detalhe or "permission" in detalhe.lower():
            sys.exit("ERRO: a chave da ElevenLabs não tem permissão de Text to Speech. Edite a chave em "
                     f"API Keys e libere Text to Speech. {detalhe}")
        if e.code == 401:
            sys.exit(f"ERRO: a ElevenLabs recusou a chave (ELEVENLABS_API_KEY). {detalhe}")
        if e.code in (402, 429) or "quota" in detalhe.lower():
            sys.exit(f"ERRO: sem créditos ou limite da ElevenLabs agora ({e.code}). {detalhe}")
        sys.exit(f"ERRO: ElevenLabs respondeu {e.code}: {detalhe}")
    except (OSError, ValueError) as e:
        sys.exit(f"ERRO: a ElevenLabs não respondeu ({type(e).__name__}: {e}). Tente de novo em instantes.")


def _eleven_vozes() -> list[dict]:
    return _eleven("/voices").get("voices", [])


def _eleven_voz(pedido: str) -> tuple[str, str]:
    """(voice_id, nome). Aceita o id, o nome da voz na sua biblioteca, ou "masculina"/"feminina"
    (ELEVENLABS_VOZ_MASCULINA / _FEMININA, senão ELEVENLABS_VOZ, senão a 1ª voz da biblioteca com esse gênero)."""
    pedido = (pedido or "").strip()
    genero = {"masculina": "male", "feminina": "female"}.get(pedido.lower())
    if genero:
        env = os.environ.get(f"ELEVENLABS_VOZ_{pedido.upper()}") or os.environ.get("ELEVENLABS_VOZ", "")
        if env:
            pedido, genero = env.strip(), None
    lista = _eleven_vozes()
    alvo = pedido.lower()
    for v in lista:
        nome = v.get("name", "")
        if pedido and (v.get("voice_id") == pedido or nome.lower() == alvo or nome.split(" - ")[0].strip().lower() == alvo):
            return v["voice_id"], nome
    if genero:
        # Vozes brasileiras primeiro (sotaque certo), depois as próprias da conta, depois as prontas.
        def ordem(v: dict) -> tuple:
            lb = v.get("labels") or {}
            sotaque = lb.get("accent", "").lower()
            br = "brazil" in sotaque or "portug" in sotaque or lb.get("language", "").lower().startswith("pt")
            return (not br, v.get("category") == "premade")
        for v in sorted(lista, key=ordem):
            if (v.get("labels") or {}).get("gender", "").lower() == genero:
                return v["voice_id"], v.get("name", "")
    if len(pedido) >= 18 and pedido.isalnum():       # id de uma voz que não está na lista
        return pedido, pedido
    nomes = ", ".join(v.get("name", "") for v in lista[:15])
    sys.exit(f"ERRO: não achei a voz '{pedido}' na ElevenLabs. Vozes da conta: {nomes}")


def _velocidade_eleven(v: str) -> float:
    try:
        pct = float(str(v).strip().rstrip("%") or 0)
    except ValueError:
        pct = 0.0
    return max(0.7, min(1.2, 1 + pct / 100))


def palavras_dos_caracteres(al: dict) -> list[dict]:
    """O alinhamento por caractere da ElevenLabs → palavras com início e fim."""
    chars = al.get("characters") or []
    ini = al.get("character_start_times_seconds") or []
    fim = al.get("character_end_times_seconds") or []
    palavras, atual, t0, t1 = [], "", 0.0, 0.0
    for c, a, b in zip(chars, ini, fim):
        if c.isspace():
            if atual.strip():
                palavras.append({"texto": atual, "ini": round(t0, 3), "fim": round(t1, 3)})
            atual = ""
            continue
        if not atual:
            t0 = a
        atual += c
        t1 = b
    if atual.strip():
        palavras.append({"texto": atual, "ini": round(t0, 3), "fim": round(t1, 3)})
    return palavras


def _narrar_eleven(texto: str, a, saida: Path) -> tuple[str, list[dict]]:
    import base64
    voz_id, nome = _eleven_voz(a.voz)
    modelo = a.modelo or os.environ.get("ELEVENLABS_MODELO", "") or "eleven_multilingual_v2"
    ajustes = {"stability": a.estabilidade, "similarity_boost": 0.8, "style": a.estilo,
               "use_speaker_boost": True, "speed": _velocidade_eleven(a.velocidade)}
    r = _eleven(f"/text-to-speech/{voz_id}/with-timestamps?output_format=mp3_44100_128",
                {"text": texto, "model_id": modelo, "voice_settings": ajustes}, timeout=600)
    audio = base64.b64decode(r.get("audio_base64") or "")
    if len(audio) < 1000:
        sys.exit("ERRO: a ElevenLabs devolveu um áudio vazio")
    saida.write_bytes(audio)
    return f"{nome} (ElevenLabs, {modelo})", palavras_dos_caracteres(r.get("alignment") or {})


def _narrar_edge(texto: str, a, saida: Path) -> tuple[str, list[dict]]:
    import asyncio
    edge = _edge_tts()
    voz = VOZES_PADRAO.get(a.voz.lower(), a.voz)
    palavras: list[dict] = []

    async def gerar() -> None:
        kw = {"rate": a.velocidade, "pitch": a.tom}
        try:
            com = edge.Communicate(texto, voz, boundary="WordBoundary", **kw)
        except TypeError:                     # edge-tts antigo: já manda palavra a palavra
            com = edge.Communicate(texto, voz, **kw)
        with open(saida, "wb") as f:
            async for c in com.stream():
                if c["type"] == "audio":
                    f.write(c["data"])
                elif c["type"] == "WordBoundary":
                    ini = _tempo_100ns(c["offset"])
                    palavras.append({"texto": c["text"], "ini": round(ini, 3),
                                     "fim": round(ini + _tempo_100ns(c["duration"]), 3)})

    try:
        asyncio.run(gerar())
    except Exception as e:  # noqa: BLE001
        saida.unlink(missing_ok=True)
        sys.exit(f"ERRO: a voz não respondeu ({e}). Precisa de internet; tente de novo em instantes.")
    if not saida.is_file() or saida.stat().st_size < 1000:
        sys.exit(f"ERRO: a narração saiu vazia (voz {voz} existe? veja: ferramentas.py vozes)")
    return f"{voz} (voz simples)", palavras


def narrar(a) -> None:
    """Roteiro (texto ou .txt) → MP3 narrado, mais as palavras com o tempo de cada uma (.json, para
    legendar sem o Whisper) e um .srt. Com ELEVENLABS_API_KEY usa as vozes da ElevenLabs (naturais);
    sem ela, a voz simples (edge-tts)."""
    texto = _texto_roteiro(a.texto)
    if not texto:
        sys.exit("ERRO: o roteiro está vazio")
    saida = Path(a.saida).with_suffix(".mp3")
    motor = a.motor if a.motor != "auto" else ("elevenlabs" if _eleven_chave() else "simples")
    if motor == "elevenlabs" and not _eleven_chave():
        sys.exit("ERRO: falta ELEVENLABS_API_KEY no servidor (sudo nano /etc/jarvis/jarvis.env)")
    aviso = ""
    if motor == "elevenlabs":
        try:
            voz, palavras = _narrar_eleven(texto, a, saida)
        except SystemExit as e:
            if a.motor == "elevenlabs":            # pediram ElevenLabs explicitamente: falha de verdade
                raise
            # No automático, o vídeo não pode ficar sem voz: usa a simples e diz por quê.
            aviso = f"AVISO: a ElevenLabs falhou e usei a voz simples. Motivo: {e.code}"
            saida.unlink(missing_ok=True)
            a.voz = a.voz if a.voz.lower() in VOZES_PADRAO else "masculina"
            voz, palavras = _narrar_edge(texto, a, saida)
    else:
        voz, palavras = _narrar_edge(texto, a, saida)
    saida.with_suffix(".json").write_text(json.dumps(palavras, ensure_ascii=False), encoding="utf-8")
    if palavras:
        _, srt = montar_legendas(palavras, 4, 1080, 1920, "#FFFFFF", "Arial", 300)
        saida.with_suffix(".srt").write_text(srt, encoding="utf-8")
    dur = _duracao(saida) or 0
    print(f"OK {saida} ({dur:.1f}s, voz {voz}, {len(palavras)} palavras; tempos em {saida.with_suffix('.json').name})")
    if aviso:
        print(aviso)


def vozes(a) -> None:
    if _eleven_chave() and a.motor != "simples":
        print("Vozes da ElevenLabs (nome | gênero | sotaque | id):")
        for v in _eleven_vozes():
            lb = v.get("labels") or {}
            print(f"{v.get('name', '')} | {lb.get('gender', '')} | {lb.get('accent', '')} | {v.get('voice_id', '')}")
        return
    import asyncio
    edge = _edge_tts()
    lista = asyncio.run(edge.list_voices())
    for v in lista:
        if v.get("Locale", "").lower().startswith(a.idioma.lower()):
            print(f"{v['ShortName']}  ({v.get('Gender', '')})")


# ── trilhas (biblioteca de músicas da agência) ────────────────────────────────
def pasta_trilhas() -> Path | None:
    """A biblioteca de músicas: HAIZEN_TRILHAS, ou "JARVIS - trilhas" ao lado da pasta CLIENTES no Drive."""
    candidatos = [os.environ.get("HAIZEN_TRILHAS", "")]
    if os.environ.get("HAIZEN_RAIZ_DRIVE"):
        candidatos.append(str(Path(os.environ["HAIZEN_RAIZ_DRIVE"]) / "JARVIS - trilhas"))
    candidatos.append("G:/Meu Drive/JARVIS - trilhas")
    for c in candidatos:
        if c and Path(c).is_dir():
            return Path(c)
    return None


def _lista_trilhas(raiz: Path | None) -> list[Path]:
    if not raiz:
        return []
    return sorted(f for f in raiz.rglob("*") if f.is_file() and f.suffix.lower() in AUDIOS)


def trilhas(a) -> None:
    """As músicas da biblioteca, com o clima (subpasta) e a duração. Músicas livres de direitos."""
    raiz = pasta_trilhas()
    if not raiz:
        sys.exit("ERRO: não achei a pasta de trilhas (crie 'JARVIS - trilhas' no Drive, ao lado de CLIENTES)")
    achadas = []
    for f in _lista_trilhas(raiz):
        clima = f.parent.relative_to(raiz).as_posix() if f.parent != raiz else "geral"
        if a.clima and a.clima.lower() not in (clima + " " + f.stem).lower():
            continue
        dur = _duracao(f)
        achadas.append(f"{clima} | {f.stem} | {dur:.0f}s | {f}" if dur else f"{clima} | {f.stem} | ? | {f}")
    if not achadas:
        print(f"Nenhuma música{' com ' + repr(a.clima) if a.clima else ''} em {raiz}.")
        return
    print("clima | nome | duração | arquivo")
    print("\n".join(achadas[:80]))


# ── mixagem: narração + música com ducking, no volume certo das redes ─────────
def _tem_audio(arquivo: Path) -> bool:
    r = subprocess.run([ffmpeg(), "-nostdin", "-i", str(arquivo)], capture_output=True, text=True, errors="replace",
                       stdin=subprocess.DEVNULL)
    return "Audio:" in (r.stderr or "")


def filtro_mixagem(*, dur: float, narracao: bool, musica: bool, original: bool, volume_musica: float,
                   atraso: float, i_narr: int, i_mus: int) -> tuple[str, str]:
    """(filter_complex, rótulo da saída). A música abaixa sozinha quando a voz fala (ducking)."""
    partes, mix = [], []
    fade_fim = max(0.0, dur - 2.0)
    if narracao:
        ms = int(max(0.0, atraso) * 1000)
        partes.append(f"[{i_narr}:a]aresample=48000,aformat=channel_layouts=stereo,adelay={ms}|{ms},"
                      f"apad,atrim=0:{dur:.3f}[voz]")
    if musica:
        partes.append(f"[{i_mus}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=0:{dur:.3f},"
                      f"volume={volume_musica:.3f},afade=t=in:st=0:d=1,afade=t=out:st={fade_fim:.3f}:d=2[mus]")
    if narracao and musica:
        partes.append("[voz]asplit=2[voz1][vozc]")
        partes.append("[mus][vozc]sidechaincompress=threshold=0.02:ratio=6:attack=15:release=350:makeup=1[musd]")
        mix += ["[voz1]", "[musd]"]
    elif narracao:
        mix.append("[voz]")
    elif musica:
        mix.append("[mus]")
    if original:
        partes.append(f"[0:a]aresample=48000,aformat=channel_layouts=stereo,apad,atrim=0:{dur:.3f}[orig]")
        mix.append("[orig]")
    if len(mix) > 1:
        partes.append("".join(mix) + f"amix=inputs={len(mix)}:duration=first:normalize=0[mx]")
        fonte = "[mx]"
    else:
        fonte = mix[0]
    # -14 LUFS: o volume que Instagram, TikTok e YouTube esperam (nem baixo nem estourado).
    partes.append(f"{fonte}loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[aout]")
    return ";".join(partes), "[aout]"


def mixar(a) -> None:
    """Põe narração e/ou música num vídeo pronto: a música entra em loop, abaixa quando a voz fala,
    entra e sai suave, e o áudio final fica no volume das redes sociais."""
    video, saida = Path(a.video), Path(a.saida)
    narr = Path(a.narracao) if a.narracao else None
    mus = Path(a.musica) if a.musica else None
    for f in (video, narr, mus):
        if f and not f.is_file():
            sys.exit(f"ERRO: não achei {f}")
    if not narr and not mus:
        sys.exit("ERRO: informe --narracao e/ou --musica")
    dur_video = _duracao(video) or 0
    dur_narr = (_duracao(narr) or 0) + max(0.0, a.atraso) if narr else 0
    dur = dur_video
    estender = 0.0
    if narr and dur_narr + 0.4 > dur_video:
        if a.estender:
            estender = dur_narr + 0.6 - dur_video
            dur = dur_video + estender
        else:
            print(f"AVISO: a narração ({dur_narr:.1f}s) passa do vídeo ({dur_video:.1f}s) e vai ser cortada. "
                  "Alongue as cenas ou use --estender (congela o último quadro).")
    original = a.manter_audio and _tem_audio(video)
    ff = ffmpeg()
    cmd = [ff, "-nostdin", "-y", "-loglevel", "error", "-i", str(video)]
    i = 1
    i_narr = i_mus = -1
    if narr:
        cmd += ["-i", str(narr)]; i_narr = i; i += 1
    if mus:
        cmd += ["-stream_loop", "-1", "-i", str(mus)]; i_mus = i; i += 1
    filtro, rot = filtro_mixagem(dur=dur, narracao=bool(narr), musica=bool(mus), original=original,
                                 volume_musica=a.volume_musica, atraso=a.atraso, i_narr=i_narr, i_mus=i_mus)
    if estender:
        filtro = f"[0:v]tpad=stop_mode=clone:stop_duration={estender:.3f}[vout];" + filtro
        cmd += ["-filter_complex", filtro, "-map", "[vout]", "-map", rot, "-c:v", "libx264", "-preset", "veryfast",
                "-crf", "20", "-pix_fmt", "yuv420p"]
    else:
        cmd += ["-filter_complex", filtro, "-map", "0:v:0", "-map", rot, "-c:v", "copy"]
    cmd += ["-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-t", f"{dur:.3f}", "-movflags", "+faststart", str(saida)]
    r = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace")
    if r.returncode != 0:
        sys.exit(f"ERRO: a mixagem falhou ({(r.stderr or '')[-400:]})")
    print(f"OK {saida} ({dur:.1f}s; " + ", ".join(x for x in (
        "narração" if narr else "", (f"música a {int(a.volume_musica * 100)}%" + (" abaixando na voz" if narr else "")) if mus else "",
        "som original" if original else "") if x) + "; -14 LUFS)")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="ferramentas", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("verificar").set_defaults(f=verificar)
    s = sub.add_parser("inventario"); s.add_argument("pasta"); s.add_argument("--max", type=int, default=60); s.set_defaults(f=inventario)
    s = sub.add_parser("cores"); s.add_argument("imagem"); s.add_argument("-n", type=int, default=6); s.set_defaults(f=cores)
    s = sub.add_parser("render"); s.add_argument("html"); s.add_argument("saida")
    s.add_argument("--largura", type=int, required=True); s.add_argument("--altura", type=int, required=True)
    s.add_argument("--escala", type=float, default=1); s.add_argument("--pagina-inteira", action="store_true"); s.set_defaults(f=render)
    s = sub.add_parser("animar"); s.add_argument("html"); s.add_argument("saida")
    s.add_argument("--largura", type=int, required=True); s.add_argument("--altura", type=int, required=True)
    s.add_argument("--segundos", type=float, default=8); s.add_argument("--fps", type=int, default=30)
    s.add_argument("--musica", default=""); s.set_defaults(f=animar)
    s = sub.add_parser("legendar"); s.add_argument("video"); s.add_argument("saida")
    s.add_argument("--por-linha", type=int, default=4); s.add_argument("--cor", default="#FFD400")
    s.add_argument("--fonte", default="Montserrat ExtraBold"); s.add_argument("--margem", type=int, default=None)
    s.add_argument("--palavras", default="", help=".json da narração (tempos exatos, sem Whisper)")
    s.add_argument("--atraso", type=float, default=0, help="segundos em que a narração começa")
    s.set_defaults(f=legendar)
    s = sub.add_parser("video"); s.add_argument("saida"); s.add_argument("--entradas", nargs="+", required=True)
    s.add_argument("--largura", type=int, default=1080); s.add_argument("--altura", type=int, default=1920)
    s.add_argument("--dur-imagem", type=float, default=3); s.add_argument("--max-clipe", type=float, default=5)
    s.add_argument("--zoom", action="store_true", help="aproximação lenta nas imagens")
    s.add_argument("--musica", default=""); s.set_defaults(f=video)
    s = sub.add_parser("narrar"); s.add_argument("texto", help="o roteiro ou um .txt"); s.add_argument("saida")
    s.add_argument("--voz", default="masculina", help="masculina, feminina ou o nome (ferramentas.py vozes)")
    s.add_argument("--velocidade", default="+0%"); s.add_argument("--tom", default="+0Hz")
    s.add_argument("--motor", default="auto", choices=["auto", "elevenlabs", "simples"])
    s.add_argument("--modelo", default="", help="ElevenLabs: eleven_multilingual_v2 (padrão), eleven_v3...")
    s.add_argument("--estabilidade", type=float, default=0.45, help="ElevenLabs: menor = mais expressiva")
    s.add_argument("--estilo", type=float, default=0.25, help="ElevenLabs: 0 a 1, mais interpretação")
    s.set_defaults(f=narrar)
    s = sub.add_parser("vozes"); s.add_argument("--idioma", default="pt-BR")
    s.add_argument("--motor", default="auto"); s.set_defaults(f=vozes)
    s = sub.add_parser("trilhas"); s.add_argument("--clima", default=""); s.set_defaults(f=trilhas)
    s = sub.add_parser("mixar"); s.add_argument("video"); s.add_argument("saida")
    s.add_argument("--narracao", default=""); s.add_argument("--musica", default="")
    s.add_argument("--volume-musica", type=float, default=0.18)
    s.add_argument("--atraso", type=float, default=0.3, help="segundos até a voz começar")
    s.add_argument("--manter-audio", action="store_true", help="mantém o som original do vídeo")
    s.add_argument("--estender", action="store_true", help="congela o último quadro se a voz for mais longa")
    s.set_defaults(f=mixar)
    a = ap.parse_args(argv)
    a.f(a)


if __name__ == "__main__":
    main()

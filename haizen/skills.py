"""Skills do Claude Code para os agentes da HAIZEN.

Skills são pastas com um SKILL.md (e às vezes scripts) que o Claude Code carrega quando a tarefa pede:
ensinam um jeito melhor de fazer algo (design sem cara de IA, Word/PowerPoint editáveis etc.).
As skills prontas vêm do repositório aberto da Anthropic (github.com/anthropics/skills) e ficam na
pasta de skills do usuário que roda o Atlas (~/.claude/skills). Quais skills cada agente deve usar
fica em skills.json, nos dados do Atlas, e entra no CLAUDE.md da pasta do trabalho.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import threading
import urllib.request
import zipfile
from pathlib import Path

# de onde vem cada conjunto de skills: (zip do GitHub, git)
FONTES = {
    "anthropic": ("https://codeload.github.com/anthropics/skills/zip/refs/heads/main",
                  "https://github.com/anthropics/skills.git"),
    "remotion": ("https://codeload.github.com/remotion-dev/skills/zip/refs/heads/main",
                 "https://github.com/remotion-dev/skills.git"),
    "hyperframes": ("https://codeload.github.com/heygen-com/hyperframes/zip/refs/heads/main",
                    "https://github.com/heygen-com/hyperframes.git"),
    "gsap": ("https://codeload.github.com/greensock/gsap-skills/zip/refs/heads/main",
             "https://github.com/greensock/gsap-skills.git"),
}
REPO_ZIP, REPO_GIT = FONTES["anthropic"]
SO_PASTA_SKILLS = {"hyperframes"}   # o repositório inteiro tem ~400 MB

# nome → (para que serve, em português, agentes que usam por padrão)
CATALOGO: dict[str, dict] = {
    "frontend-design": {"descricao": "Sites e páginas com design forte, sem cara de modelo genérico de IA.",
                        "uso": "ao criar ou mudar o visual de site, landing page ou qualquer peça em HTML",
                        "agentes": ["dev", "designer", "criativos", "social"]},
    "canvas-design": {"descricao": "Arte visual (PNG/PDF) com conceito e filosofia de design.",
                      "uso": "ao criar uma peça visual estática do zero, para chegar num conceito forte",
                      "agentes": ["designer", "criativos", "social"]},
    "theme-factory": {"descricao": "Temas visuais profissionais prontos ou sob medida para documentos e apresentações.",
                      "uso": "para dar um tema visual coerente a apresentações, propostas e relatórios",
                      "agentes": ["comercial", "designer", "financeiro"]},
    "docx": {"descricao": "Documentos Word editáveis (com formatação, tabelas, comentários).",
             "uso": "quando o pedido pedir Word/.docx ou um documento que o cliente vá editar",
             "agentes": ["comercial", "atendimento", "financeiro", "gerente"]},
    "pptx": {"descricao": "Apresentações PowerPoint editáveis.",
             "uso": "quando o pedido pedir apresentação, PowerPoint ou .pptx",
             "agentes": ["comercial", "designer"]},
    "xlsx": {"descricao": "Planilhas Excel com fórmulas, formatação e gráficos.",
             "uso": "quando o pedido pedir planilha, Excel ou .xlsx",
             "agentes": ["financeiro", "comercial", "trafego"]},
    "pdf": {"descricao": "Ler, juntar, separar, preencher formulários e gerar PDFs.",
            "uso": "para ler PDFs enviados, preencher formulário em PDF ou juntar/separar PDFs",
            "agentes": ["comercial", "atendimento", "financeiro", "dev"]},
    "webapp-testing": {"descricao": "Testa sites com navegador automático (cliques, telas, erros).",
                       "uso": "para testar o site pronto antes de entregar (links, formulários, celular)",
                       "agentes": ["dev"]},
    "brand-guidelines": {"descricao": "Modelo de skill de manual de marca (cores e tipografia aplicadas).",
                         "uso": "como exemplo de aplicar manual de marca de forma consistente",
                         "agentes": []},
    "skill-creator": {"descricao": "Ensina a criar skills novas (para as skills da HAIZEN).",
                      "uso": "quando o pedido for criar ou melhorar uma skill",
                      "agentes": ["gerente"]},
    # Remotion (oficiais): motion graphics em React, renderizado em MP4. Grátis para empresas de até 3 pessoas.
    "remotion-best-practices": {"fonte": "remotion", "descricao": "Remotion: porta de entrada (indica a skill certa para cada parte).",
                                "uso": "SEMPRE que for fazer motion graphics com Remotion, antes das outras remotion-*",
                                "agentes": ["video"]},
    "remotion-markup": {"fonte": "remotion", "descricao": "Remotion: animação, tipografia cinética, efeitos e cenas.",
                        "uso": "ao escrever as cenas e animações do vídeo em Remotion",
                        "agentes": ["video"]},
    "remotion-create": {"fonte": "remotion", "descricao": "Remotion: estrutura do projeto e das composições.",
                        "uso": "ao montar a composição (use o projeto de `remotion_projeto`, não crie outro)",
                        "agentes": ["video"]},
    "remotion-elements": {"fonte": "remotion", "descricao": "Remotion: componentes prontos (títulos, fundos, gráficos, legendas).",
                          "uso": "para títulos, fundos, gráficos e estilos de legenda prontos",
                          "agentes": ["video"]},
    "remotion-captions": {"fonte": "remotion", "descricao": "Remotion: legendas animadas.",
                          "uso": "para legenda animada dentro do vídeo em Remotion",
                          "agentes": ["video"]},
    "remotion-multimedia": {"fonte": "remotion", "descricao": "Remotion: vídeo e áudio dentro da composição.",
                            "uso": "para usar clipes e áudio do cliente dentro do Remotion",
                            "agentes": ["video"]},
    "remotion-render": {"fonte": "remotion", "descricao": "Remotion: exportar o vídeo (MP4) ou quadros.",
                        "uso": "para conferir quadros e exportar (prefira a ferramenta `remotion_render`)",
                        "agentes": ["video"]},
    # HyperFrames (HeyGen, Apache 2.0): vídeo em HTML + GSAP, feito para agentes. Motor principal de motion.
    "hyperframes": {"fonte": "hyperframes", "descricao": "HyperFrames: porta de entrada (contrato do vídeo, ciclo de trabalho, o que cada tipo de vídeo pede).",
                    "uso": "SEMPRE que for fazer motion/vídeo de marca com HyperFrames, antes de escrever o HTML",
                    "agentes": ["video"]},
    "hyperframes-cli": {"fonte": "hyperframes", "descricao": "HyperFrames: checar, ver quadros e renderizar.",
                        "uso": "para entender checagem/quadros/render (rode pelas ferramentas hyperframes_*, nunca npx)",
                        "agentes": ["video"]},
    "hyperframes-registry": {"fonte": "hyperframes", "descricao": "HyperFrames: ~450 blocos prontos (transições, tipografia cinética, 3D, câmera).",
                             "uso": "antes de construir à mão qualquer efeito com nome (use hyperframes_catalogo/adicionar)",
                             "agentes": ["video"]},
    # GSAP (oficiais, MIT): a biblioteca de animação usada no HyperFrames.
    "gsap-core": {"fonte": "gsap", "descricao": "GSAP: animação básica, easing, transformações.",
                  "uso": "ao animar elementos no HyperFrames", "agentes": ["video"]},
    "gsap-timeline": {"fonte": "gsap", "descricao": "GSAP: timelines, sequência e sobreposição de animações.",
                      "uso": "ao coreografar as cenas (ritmo, sobreposição, labels)", "agentes": ["video"]},
    "gsap-plugins": {"fonte": "gsap", "descricao": "GSAP: SplitText, DrawSVG, MorphSVG, MotionPath e outros (todos grátis).",
                     "uso": "para tipografia letra a letra, logo se desenhando (DrawSVG) e morph de formas",
                     "agentes": ["video"]},
    "gsap-utils": {"fonte": "gsap", "descricao": "GSAP: utilitários (interpolar, mapear, distribuir).",
                   "uso": "para distribuir e escalonar muitos elementos", "agentes": ["video"]},
    "gsap-performance": {"fonte": "gsap", "descricao": "GSAP: animação leve e sem engasgo.",
                         "uso": "quando o vídeo tiver muitos elementos animados", "agentes": ["video"]},
}

_TRAVA = threading.Lock()
_ESTADO = {"instalando": False, "mensagem": ""}


def pasta_skills() -> Path:
    return Path.home() / ".claude" / "skills"


def _arq_config() -> Path:
    from core.data_paths import data_dir
    return Path(data_dir()) / "skills.json"


def config() -> dict:
    """{agente: [skills]}: o padrão do catálogo, com o que você mudou por cima."""
    padrao: dict[str, list[str]] = {}
    for nome, info in CATALOGO.items():
        for ag in info["agentes"]:
            padrao.setdefault(ag, []).append(nome)
    try:
        salvo = json.loads(_arq_config().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        salvo = {}
    # skills que entraram no catálogo depois que você salvou a escolha de um agente: entram no padrão dele
    conhecidas = set(salvo.get("_catalogo") or [n for n, i in CATALOGO.items()
                                                 if i.get("fonte") not in {"hyperframes", "gsap"}])
    out = dict(padrao)
    for ag, v in salvo.items():
        if ag.startswith("_") or not isinstance(v, list):
            continue
        novas = [n for n in padrao.get(ag, []) if n not in conhecidas and n not in v]
        out[ag] = list(v) + novas
    return out


def definir(agente: str, nomes: list[str]) -> dict:
    try:
        salvo = json.loads(_arq_config().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        salvo = {}
    salvo[agente] = [n for n in dict.fromkeys(nomes) if n]
    salvo["_catalogo"] = list(CATALOGO)
    _arq_config().write_text(json.dumps(salvo, ensure_ascii=False, indent=1), encoding="utf-8")
    return config()


def instaladas() -> list[str]:
    p = pasta_skills()
    try:
        return sorted(d.name for d in p.iterdir() if (d / "SKILL.md").is_file())
    except OSError:
        return []


def _descricao(skill_md: Path) -> str:
    try:
        texto = skill_md.read_text(encoding="utf-8")
    except OSError:
        return ""
    if texto.startswith("---"):
        for linha in texto.split("---", 2)[1].splitlines():
            if linha.strip().startswith("description:"):
                return linha.split(":", 1)[1].strip().strip('"')[:300]
    return ""


def estado() -> dict:
    inst = set(instaladas())
    todas = list(CATALOGO) + sorted(n for n in inst if n not in CATALOGO)
    lista = []
    for n in todas:
        info = CATALOGO.get(n, {})
        lista.append({"nome": n, "descricao": info.get("descricao") or _descricao(pasta_skills() / n / "SKILL.md"),
                      "instalada": n in inst, "fonte": info.get("fonte", "anthropic") if info else "local"})
    return {"pasta": str(pasta_skills()), "skills": lista, "agentes": config(), **_ESTADO}


def _baixar_repo(destino: Path, fonte: str = "anthropic") -> Path:
    """O repositório de skills: pelo zip do GitHub ou, se não der, pelo git."""
    zip_url, git_url = FONTES[fonte]
    destino = destino / fonte
    destino.mkdir(parents=True, exist_ok=True)
    arq = destino / "skills.zip"
    if fonte in SO_PASTA_SKILLS:                  # repositório enorme: baixa só a pasta skills/
        raiz = destino / "git"
        cmds = [["git", "clone", "-q", "--depth", "1", "--filter=blob:none", "--sparse", git_url, str(raiz)],
                ["git", "-C", str(raiz), "sparse-checkout", "set", "skills"]]
        for c in cmds:
            r = subprocess.run(c, capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL)
            if r.returncode != 0:
                raise RuntimeError(f"não consegui baixar as skills de {fonte} ({(r.stderr or '').strip()[:200]})")
        return raiz / "skills"
    try:
        req = urllib.request.Request(zip_url, headers={"User-Agent": "JarvisHAIZEN"})
        with urllib.request.urlopen(req, timeout=180) as r, open(arq, "wb") as f:
            shutil.copyfileobj(r, f)
        with zipfile.ZipFile(arq) as z:
            z.extractall(destino / "zip")
        raiz = next(d for d in (destino / "zip").iterdir() if d.is_dir())
    except Exception:  # noqa: BLE001
        raiz = destino / "git"
        r = subprocess.run(["git", "clone", "-q", "--depth", "1", git_url, str(raiz)],
                           capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL)
        if r.returncode != 0:
            raise RuntimeError(f"não consegui baixar as skills de {fonte} ({(r.stderr or '').strip()[:200]})")
    return raiz / "skills" if (raiz / "skills").is_dir() else raiz


def instalar(nomes: list[str] | None = None) -> dict:
    """Baixa o repositório de skills da Anthropic e copia as escolhidas (padrão: todas do catálogo)
    para ~/.claude/skills. Atualiza as que já existem."""
    nomes = [n for n in (nomes or list(CATALOGO)) if n in CATALOGO]
    with _TRAVA:
        _ESTADO.update(instalando=True, mensagem="Baixando as skills (Anthropic, Remotion, HyperFrames e GSAP)…")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            origens = {f: _baixar_repo(Path(tmp), f)
                       for f in dict.fromkeys(CATALOGO[n].get("fonte", "anthropic") for n in nomes)}
            destino = pasta_skills()
            destino.mkdir(parents=True, exist_ok=True)
            feitas, faltam = [], []
            for n in nomes:
                origem = origens[CATALOGO[n].get("fonte", "anthropic")]
                src = next((p for p in (origem / n, origem / "document-skills" / n, origem / "skills" / n)
                            if (p / "SKILL.md").is_file()), None)
                if not src:
                    faltam.append(n)
                    continue
                alvo = destino / n
                if alvo.exists():
                    shutil.rmtree(alvo)
                shutil.copytree(src, alvo)
                feitas.append(n)
        msg = f"{len(feitas)} skills instaladas" + (f"; não achei: {', '.join(faltam)}" if faltam else "")
        _ESTADO.update(mensagem=msg)
        return {"instaladas": feitas, "faltando": faltam, "mensagem": msg}
    except Exception as e:  # noqa: BLE001
        _ESTADO.update(mensagem=f"Não consegui instalar: {e}")
        raise
    finally:
        _ESTADO.update(instalando=False)


def instalar_em_segundo_plano(nomes: list[str] | None = None) -> None:
    threading.Thread(target=lambda: _tenta(instalar, nomes), daemon=True, name="skills").start()


def _tenta(f, *a):
    try:
        return f(*a)
    except Exception:  # noqa: BLE001
        return None


def remover(nome: str) -> dict:
    alvo = pasta_skills() / nome
    if alvo.is_dir() and alvo.parent == pasta_skills():
        shutil.rmtree(alvo)
    return estado()


def instrucoes(agente: str) -> list[str]:
    """Linhas do CLAUDE.md: as skills deste agente que estão instaladas, e quando usar cada uma."""
    inst = set(instaladas())
    minhas = [n for n in config().get(agente, []) if n in inst]
    if not minhas:
        return []
    linhas = ["", "## Skills (use a ferramenta Skill para carregar quando o caso pedir)"]
    for n in minhas:
        uso = CATALOGO.get(n, {}).get("uso") or _descricao(pasta_skills() / n / "SKILL.md")
        linhas.append(f"- `{n}`: {uso}.")
    linhas.append("As regras da HAIZEN e deste CLAUDE.md (marca do cliente, pasta, aprovação) valem acima das skills. "
                  "Skills de documento (docx, pptx, xlsx) só quando o pedido pedir esse formato; o padrão continua PDF.")
    return linhas


def dependencias_ok() -> dict:
    """O que as skills de documento precisam no sistema (para o diagnóstico)."""
    def tem(cmd):
        return shutil.which(cmd) is not None
    return {"node": tem("node"), "pandoc": tem("pandoc"), "libreoffice": tem("soffice") or tem("libreoffice"),
            "pdftoppm": tem("pdftoppm")}


def _versao_node() -> str:
    try:
        return subprocess.run(["node", "--version"], capture_output=True, text=True, timeout=10).stdout.strip()
    except OSError:
        return ""

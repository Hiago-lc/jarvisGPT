"""Skills do Claude Code para os agentes da HAIZEN.

Skills são pastas com um SKILL.md (e às vezes scripts) que o Claude Code carrega quando a tarefa pede:
ensinam um jeito melhor de fazer algo (design sem cara de IA, Word/PowerPoint editáveis etc.).
As skills prontas vêm de repositórios abertos (Anthropic, Remotion, HyperFrames, GSAP e os da comunidade
listados em FONTES) e ficam na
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
# Repositórios da comunidade e de plugins: travados na versão que foi revisada (skill é instrução e código de
# terceiros rodando no servidor). Para atualizar: ler o que mudou no repositório e trocar o número da versão.
_REVISADOS = {
    "plugins": ("anthropics/knowledge-work-plugins", "cda82fc853026cda5cfac488ea6d931cf5c89859"),
    "marketing": ("coreyhaines31/marketingskills", "52e78c716af775e50b80f72025413872aa0b09b5"),
    "superpowers": ("obra/superpowers", "522986dabe61efd8bee711a6ffe30df679cf6195"),
    "uiux": ("nextlevelbuilder/ui-ux-pro-max-skill", "08bf7cb659675b8a5a7957904bc36315f0f798fe"),
}
for _f, (_repo, _versao) in _REVISADOS.items():
    FONTES[_f] = (f"https://codeload.github.com/{_repo}/zip/{_versao}", f"https://github.com/{_repo}.git")
CONTEXT7 = "https://mcp.context7.com/mcp"      # documentação atualizada de bibliotecas: conexão, não download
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
    # Os departamentos do post de referência (o que já estava acima não se repete aqui).
    "systematic-debugging": {"fonte": "superpowers", "departamento": "programacao",
        "descricao": "Superpowers: achar a causa do defeito antes de consertar.",
        "uso": "quando algo não funciona, antes de sair mudando código",
        "agentes": ["dev", "testes"]},
    "test-driven-development": {"fonte": "superpowers", "departamento": "programacao",
        "descricao": "Superpowers: escrever o teste antes do código.",
        "uso": "em sistema com regra de negócio (cálculo, cadastro, integração)",
        "agentes": ["dev"]},
    "verification-before-completion": {"fonte": "superpowers", "departamento": "programacao",
        "descricao": "Superpowers: provar que funciona antes de dizer que acabou.",
        "uso": "SEMPRE antes de declarar site ou sistema pronto",
        "agentes": ["dev", "testes"]},
    "writing-plans": {"fonte": "superpowers", "departamento": "programacao",
        "descricao": "Superpowers: plano de implementação em passos pequenos.",
        "uso": "em projeto de código com várias partes",
        "agentes": ["dev"]},
    "context7": {"fonte": "mcp", "departamento": "programacao",
        "descricao": "Documentação atual de bibliotecas e APIs (conexão, sem instalar nada).",
        "uso": "antes de usar biblioteca ou API que muda (Shopify, React, Next, Meta): `mcp__context7__resolve-library-id` e depois a consulta da documentação. Mande só o nome da biblioteca e a dúvida técnica, nunca dado de cliente",
        "agentes": ["dev"]},
    "mcp-builder": {"fonte": "anthropic", "departamento": "programacao",
        "descricao": "Cria conectores MCP para ligar o Claude a outras ferramentas.",
        "uso": "quando o pedido for integrar um sistema ao Claude ou ao Atlas",
        "agentes": ["dev"]},
    "web-artifacts-builder": {"fonte": "anthropic", "departamento": "design",
        "descricao": "Miniaplicativos em React empacotados num HTML só.",
        "uso": "para calculadora, simulador ou protótipo interativo num arquivo só",
        "agentes": ["dev"]},
    "algorithmic-art": {"fonte": "anthropic", "departamento": "design",
        "descricao": "Arte generativa com código (padronagens, texturas, fundos).",
        "uso": "para criar padronagem, textura ou fundo exclusivo da marca",
        "agentes": ["designer", "criativos"]},
    "ui-ux-pro-max": {"fonte": "uiux", "subpasta": ".claude/skills", "departamento": "design",
        "descricao": "Guia de interface: estilos, paletas, fontes e regras de usabilidade.",
        "uso": "ao definir o estilo e a usabilidade de site, loja ou app",
        "agentes": ["dev", "designer"]},
    "seo-audit": {"fonte": "marketing", "subpasta": "skills", "departamento": "marketing",
        "descricao": "Auditoria de SEO.",
        "uso": "para descobrir por que a página não aparece no Google",
        "agentes": ["seo"]},
    "programmatic-seo": {"fonte": "marketing", "subpasta": "skills", "departamento": "marketing",
        "descricao": "Páginas em escala a partir de dados.",
        "uso": "para páginas por cidade, serviço ou produto, sempre com conteúdo próprio",
        "agentes": ["seo"]},
    "ai-seo": {"fonte": "marketing", "subpasta": "skills", "departamento": "marketing",
        "descricao": "Ser citado nas respostas das IAs.",
        "uso": "quando o objetivo for aparecer no ChatGPT, Gemini e respostas de IA",
        "agentes": ["seo"]},
    "cro": {"fonte": "marketing", "subpasta": "skills", "departamento": "marketing",
        "descricao": "Conversão de páginas e formulários.",
        "uso": "ao revisar ou criar página que precisa gerar contato ou venda",
        "agentes": ["seo", "dev"]},
    "ad-creative": {"fonte": "marketing", "subpasta": "skills", "departamento": "marketing",
        "descricao": "Ângulos, títulos e variações de anúncio.",
        "uso": "ao planejar ângulos e escrever variações de anúncio",
        "agentes": ["trafego", "criativos", "redator"]},
    "marketing-psychology": {"fonte": "marketing", "subpasta": "skills", "departamento": "marketing",
        "descricao": "Gatilhos e vieses de decisão de compra.",
        "uso": "para escolher o argumento de venda, sem enganar nem criar urgência falsa",
        "agentes": ["trafego", "redator", "comercial"]},
    "social": {"fonte": "marketing", "subpasta": "skills", "departamento": "conteudo",
        "descricao": "Posts, carrosséis e roteiros por rede.",
        "uso": "ao planejar e escrever posts e carrosséis",
        "agentes": ["social", "redator"]},
    "copywriting": {"fonte": "marketing", "subpasta": "skills", "departamento": "conteudo",
        "descricao": "Texto de página e de venda.",
        "uso": "ao escrever ou reescrever texto de página, anúncio ou proposta",
        "agentes": ["redator", "comercial"]},
    "content-strategy": {"fonte": "marketing", "subpasta": "skills", "departamento": "conteudo",
        "descricao": "Temas, pilares e calendário.",
        "uso": "ao montar linha editorial e calendário",
        "agentes": ["social"]},
    "video": {"fonte": "marketing", "subpasta": "skills", "departamento": "conteudo",
        "descricao": "Estratégia e roteiro de vídeo.",
        "uso": "só para ideia, gancho e roteiro; produza com as ferramentas do Atlas, nunca com npx ou serviços externos",
        "agentes": ["video", "redator"]},
    "lead-magnets": {"fonte": "marketing", "subpasta": "skills", "departamento": "conteudo",
        "descricao": "Iscas: checklist, guia, e-book.",
        "uso": "ao criar material gratuito em troca de contato",
        "agentes": ["redator"]},
    "emails": {"fonte": "marketing", "subpasta": "skills", "departamento": "conteudo",
        "descricao": "Sequências de e-mail.",
        "uso": "ao escrever sequência de boas-vindas, recuperação ou nutrição",
        "agentes": ["redator"]},
    "financial-statements": {"fonte": "plugins", "subpasta": "finance/skills", "departamento": "financas",
        "descricao": "DRE, balanço e fluxo de caixa.",
        "uso": "ao montar DRE, balanço ou fluxo de caixa",
        "agentes": ["controladoria"]},
    "variance-analysis": {"fonte": "plugins", "subpasta": "finance/skills", "departamento": "financas",
        "descricao": "Orçado x realizado.",
        "uso": "para explicar a diferença entre o planejado e o que aconteceu",
        "agentes": ["controladoria"]},
    "reconciliation": {"fonte": "plugins", "subpasta": "finance/skills", "departamento": "financas",
        "descricao": "Conciliação de banco e contas.",
        "uso": "para bater extrato com lançamentos",
        "agentes": ["controladoria"]},
    "cash-flow-snapshot": {"fonte": "plugins", "subpasta": "small-business/skills", "departamento": "financas",
        "descricao": "Previsão de caixa de 30, 60 e 90 dias.",
        "uso": "para prever o caixa a partir de planilha ou CSV",
        "agentes": ["controladoria"]},
    "invoice-chase": {"fonte": "plugins", "subpasta": "small-business/skills", "departamento": "financas",
        "descricao": "Cobrança de quem atrasou.",
        "uso": "para escrever a cobrança; o envio é sempre do dono",
        "agentes": ["financeiro"]},
    "pricing": {"fonte": "marketing", "subpasta": "skills", "departamento": "financas",
        "descricao": "Preço, planos e pacotes.",
        "uso": "ao definir preço, plano ou pacote",
        "agentes": ["comercial", "financeiro"]},
    "process-doc": {"fonte": "plugins", "subpasta": "operations/skills", "departamento": "operacoes",
        "descricao": "Processos e POPs.",
        "uso": "ao documentar um processo",
        "agentes": ["processos"]},
    "incident-response": {"fonte": "plugins", "subpasta": "engineering/skills", "departamento": "operacoes",
        "descricao": "Crise: triagem, aviso e pós-crise.",
        "uso": "quando algo saiu do ar ou virou reclamação pública",
        "agentes": ["processos"]},
    "runbook": {"fonte": "plugins", "subpasta": "operations/skills", "departamento": "operacoes",
        "descricao": "Passo a passo de tarefa repetida.",
        "uso": "para tarefa que outra pessoa vai repetir",
        "agentes": ["processos"]},
    "status-report": {"fonte": "plugins", "subpasta": "operations/skills", "departamento": "operacoes",
        "descricao": "Relatório de status com indicadores e riscos.",
        "uso": "ao relatar o andamento de projeto ou mês",
        "agentes": ["processos", "atendimento"]},
    "internal-comms": {"fonte": "anthropic", "departamento": "operacoes",
        "descricao": "Comunicados, newsletter e FAQ interno.",
        "uso": "ao escrever comunicado ou FAQ para equipe",
        "agentes": ["processos", "atendimento"]},
    "review-contract": {"fonte": "plugins", "subpasta": "legal/skills", "departamento": "juridico",
        "descricao": "Análise de contrato, cláusula por cláusula.",
        "uso": "ao analisar contrato (use o método; a lei é a brasileira)",
        "agentes": ["juridico"]},
    "triage-nda": {"fonte": "plugins", "subpasta": "legal/skills", "departamento": "juridico",
        "descricao": "Triagem de termo de confidencialidade.",
        "uso": "ao receber um NDA ou termo de sigilo",
        "agentes": ["juridico"]},
    "legal-risk-assessment": {"fonte": "plugins", "subpasta": "legal/skills", "departamento": "juridico",
        "descricao": "Riscos por gravidade.",
        "uso": "para classificar os riscos por gravidade e chance",
        "agentes": ["juridico", "conformidade"]},
    "compliance-check": {"fonte": "plugins", "subpasta": "legal/skills", "departamento": "juridico",
        "descricao": "Regras antes de lançar.",
        "uso": "antes de lançar campanha, promoção ou coleta de dados",
        "agentes": ["conformidade"]},
}
# Skills que já existiam no Atlas e também fazem parte dos departamentos; quem mais passa a usar.
for _n, _d, _mais in (("skill-creator", "programacao", ()), ("webapp-testing", "programacao", ("testes",)),
                      ("frontend-design", "design", ()), ("canvas-design", "design", ()), ("theme-factory", "design", ()),
                      ("xlsx", "operacoes", ("controladoria", "seo")), ("docx", "juridico", ("juridico", "redator", "processos")),
                      ("pdf", "juridico", ("juridico", "conformidade", "controladoria"))):
    CATALOGO[_n]["departamento"] = _d
    CATALOGO[_n]["agentes"] = [*CATALOGO[_n]["agentes"], *_mais]

# As que não entram, e o que o Atlas usa no lugar.
SUBSTITUIDAS = {"claude-mem": ("programacao", "Memória entre sessões: o Atlas já tem a dele, separada por cliente. O Claude-Mem não é "
                               "skill: é um serviço que grava as conversas de todos os trabalhos num lugar só, e misturaria clientes.")}
_CATALOGO_ANTIGO = {"frontend-design", "canvas-design", "theme-factory", "docx", "pptx", "xlsx", "pdf", "webapp-testing",
                    "brand-guidelines", "skill-creator", "remotion-best-practices", "remotion-markup", "remotion-create",
                    "remotion-elements", "remotion-captions", "remotion-multimedia", "remotion-render"}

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
    conhecidas = set(salvo.get("_catalogo") or _CATALOGO_ANTIGO)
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
        return sorted(d.name for d in p.iterdir() if (d / "SKILL.md").is_file() and not d.name.startswith("."))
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
                      "instalada": n in inst or info.get("fonte") == "mcp",
                      "departamento": info.get("departamento", ""),
                      "fonte": info.get("fonte", "anthropic") if info else "local"})
    from haizen import agentes as _ags
    equipe = [a.resumo() for a in _ags.listar()]
    deps = [{"id": d, "nome": nome, "agentes": [{"nome": a["nome"], "titulo": a["titulo"]} for a in equipe if a["departamento"] == d],
             "skills": [x["nome"] for x in lista if x["departamento"] == d],
             "fora": [{"nome": n, "motivo": m} for n, (q, m) in SUBSTITUIDAS.items() if q == d]}
            for d, (nome, _) in _ags.DEPARTAMENTOS.items()]
    return {"departamentos": deps, "pasta": str(pasta_skills()), "skills": lista, "agentes": config(), **_ESTADO}


def _baixar_repo(destino: Path, fonte: str = "anthropic") -> Path:
    """O repositório de skills: pelo zip do GitHub ou, se não der, pelo git."""
    zip_url, git_url = FONTES[fonte]
    versao = _REVISADOS.get(fonte, ("", ""))[1]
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
        cmds = [["git", "clone", "-q", "--depth", "1", git_url, str(raiz)]]
        if versao:                                # a mesma versão revisada, nunca a mais nova por acaso
            cmds = [["git", "init", "-q", str(raiz)], ["git", "-C", str(raiz), "fetch", "-q", "--depth", "1", git_url, versao],
                    ["git", "-C", str(raiz), "checkout", "-q", "FETCH_HEAD"]]
        for c in cmds:
            r = subprocess.run(c, capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL)
            if r.returncode != 0:
                raise RuntimeError(f"não consegui baixar as skills de {fonte} ({(r.stderr or '').strip()[:200]})")
    if versao:
        return raiz
    return raiz / "skills" if (raiz / "skills").is_dir() else raiz


def _copiar_skill(src: Path, alvo: Path) -> None:
    """Copia a skill sem os testes dela e traz junto os arquivos do plugin que ela cita (../../shared/x.md),
    que ficariam para trás."""
    import re
    novo = alvo.with_name(f".{alvo.name}.novo")
    shutil.rmtree(novo, ignore_errors=True)
    shutil.copytree(src, novo, ignore=shutil.ignore_patterns("tests", "__pycache__", ".git", "evals"))
    raiz = src.parent.parent
    for md in list(novo.rglob("*.md")):
        texto = md.read_text(encoding="utf-8", errors="replace")
        sobe = "../" * (len(md.relative_to(novo).parts) + 1)

        def troca(m, md=md, sobe=sobe):
            origem = (raiz / m.group(1)).resolve()
            if not origem.is_file() or raiz.resolve() not in origem.parents:
                return m.group(0)
            destino = novo / "_plugin" / m.group(1)
            destino.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(origem, destino)
            return "../" * (len(md.relative_to(novo).parts) - 1) + "_plugin/" + m.group(1)
        mudado = re.sub(r"(?<![./])" + re.escape(sobe) + r"([A-Za-z][\w./-]*\.md)", troca, texto)
        if mudado != texto:
            md.write_text(mudado, encoding="utf-8")
    shutil.rmtree(alvo, ignore_errors=True)
    novo.rename(alvo)


def instalar(nomes: list[str] | None = None) -> dict:
    """Baixa os repositórios de skills e copia as escolhidas (padrão: todas do catálogo)
    para ~/.claude/skills. Atualiza as que já existem."""
    nomes = [n for n in (nomes or list(CATALOGO)) if n in CATALOGO and CATALOGO[n].get("fonte") != "mcp"]
    with _TRAVA:
        _ESTADO.update(instalando=True, mensagem="Baixando as skills dos departamentos…")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            origens, erros = {}, []
            for f in dict.fromkeys(CATALOGO[n].get("fonte", "anthropic") for n in nomes):
                try:                              # um repositório fora do ar não impede os outros
                    origens[f] = _baixar_repo(Path(tmp), f)
                except Exception as e:  # noqa: BLE001
                    erros.append(str(e))
            if not origens:
                raise RuntimeError("; ".join(erros)[:400] or "nada para baixar")
            destino = pasta_skills()
            destino.mkdir(parents=True, exist_ok=True)
            feitas, faltam = [], []
            for n in nomes:
                origem = origens.get(CATALOGO[n].get("fonte", "anthropic"))
                if origem is None:
                    faltam.append(n)
                    continue
                src = next((p for p in (origem / CATALOGO[n].get("subpasta", "") / n, origem / "document-skills" / n, origem / "skills" / n)
                            if (p / "SKILL.md").is_file()), None)
                if not src:
                    faltam.append(n)
                    continue
                _copiar_skill(src, destino / n)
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
    minhas = [n for n in config().get(agente, []) if n in inst or CATALOGO.get(n, {}).get("fonte") == "mcp"]
    if not minhas:
        return []
    linhas = ["", "## Skills (use a ferramenta Skill para carregar quando o caso pedir)"]
    for n in minhas:
        uso = CATALOGO.get(n, {}).get("uso") or _descricao(pasta_skills() / n / "SKILL.md")
        linhas.append(f"- `{n}`: {uso}.")
    linhas.append("As skills são em inglês e genéricas: responda e escreva em português do Brasil e use o cliente deste trabalho. "
                  "Onde elas pedem conector ou perguntas ao usuário, use os arquivos da pasta e siga; só pare com PERGUNTA: se "
                  "for impossível continuar. Carregue no máximo 3 por trabalho, as que mais mudam o resultado.")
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

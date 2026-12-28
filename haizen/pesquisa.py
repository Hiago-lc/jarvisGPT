"""Pesquisa de referências feita pelo Atlas ANTES de o agente de criação começar.

Deixar a busca por conta do agente falhou de dois jeitos: ele pesquisava coisa solta ou simplesmente não
pesquisava. Aqui é passo obrigatório do sistema: lê o pedido e define buscas literais em português,
procura no Pinterest/Designi/Behance, um diretor de arte OLHA as grades e fica só com as que são do mesmo
assunto e tipo de peça. Só as escolhidas entram na pasta do trabalho; o resto nem chega ao agente.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import time
from pathlib import Path

from haizen.producao import foco
from haizen.producao.layouts import MODELOS

MAX_BUSCAS, MAX_ESCOLHIDAS, MAX_IDEIAS = 3, 3, 3
# Só o segmento traz sempre o mesmo post. Estas trazem IDEIA, de qualquer ramo; muda a cada trabalho.
IDEIAS = ("publicidade criativa minimalista", "anúncio criativo minimalista", "propaganda criativa produto", "cartaz tipográfico criativo", "anúncio conceitual publicidade")


def _json(texto: str) -> dict:
    m = re.search(r"\{.*\}", texto or "", re.S)
    try:
        return json.loads(m.group(0)) if m else {}
    except ValueError:
        return {}


def _perguntar(prompt: str, pasta: Path, modelo: str, ref: str, ler: Path | None = None) -> dict:
    from haizen import executor
    args = ["-p", "Responda só com o JSON pedido na entrada.", "--output-format", "json", "--permission-mode", "dontAsk"]
    if ler:
        args += ["--allowedTools", "Read", "--add-dir", str(ler)]
    return _json(executor.rodar_claude([*args, *(["--model", modelo] if modelo else [])], prompt, pasta, 420, origem="qualidade",
                                       referencia=ref).get("result") or "")


def _reserva(t: dict) -> list[str]:
    """Buscas sem o Claude: a ocasião do pedido, ou o título do trabalho."""
    oc = foco.ocasioes(t.get("pedido") or "")
    if oc:
        return [f"criativo de {o}" for o in oc[:2]]
    palavras = [p for p in re.findall(r"[^\W\d_]{4,}", t.get("titulo") or t.get("pedido") or "")
                if foco._plano(p) not in ("criativo", "criativos", "post", "posts", "campanha", "para", "nova", "novo", "versao", "feed", "stories")]
    return [f"criativo {' '.join(palavras[:3]).lower()}"] if palavras else []


def definir_buscas(t: dict, pasta: Path, perguntar=_perguntar) -> dict:
    """{"buscas": [...], "tem_que_ter": "...", "nao_combina": "..."}"""
    from haizen import store
    cli = store.cliente_por_id(t["cliente_id"]) if t.get("cliente_id") else None
    ramo = " ".join(str(((cli or {}).get("dados") or {}).get(k) or "") for k in ("segmento", "nicho", "ramo", "servicos"))[:200]
    prompt = (
        "Um designer vai criar a peça do PEDIDO abaixo e precisa de referências. Diga o que ele digitaria no Pinterest, do jeito mais simples.\n"
        "3 buscas, em português do Brasil, de 1 a 4 palavras: 1) SÓ o segmento do cliente (\"moda masculina\", \"clínica odontológica\", \"pousada praia\"); "
        "2) \"social media\" + o segmento; 3) o segmento com a ocasião (\"natal moda masculina\") ou, sem ocasião, com o produto (\"polo masculina\"). "
        "Nunca inglês, estilo solto nem metáfora do texto.\n\n"
        f"Cliente: {(cli or {}).get('nome') or '—'} {ramo}\nPEDIDO:\n{(t.get('pedido') or '')[:2500]}\n\n"
        'Responda SÓ com JSON: {"buscas": ["segmento", "social media segmento", "segmento com ocasião ou produto"], "coisa": "o objeto principal da peça em 1 palavra (camisa, café, mala, dente)", "tem_que_ter": "o que a referência precisa mostrar, em 1 frase", '
        '"nao_combina": "o que descartar, em 1 frase"}')
    try:
        r = perguntar(prompt, pasta / "fontes", "haiku", f"{t['id']} buscas de referência")
    except Exception as e:  # noqa: BLE001
        if type(e).__name__ == "Cancelado":
            raise
        print(f"[HAIZEN] pesquisa: usando as buscas de reserva ({str(e)[:150]})")
        r = {}
    foco.preparar(t.get("pedido") or "", pasta)
    certas = []
    for b in [*(r.get("buscas") or []), *_reserva(t)]:
        tema, _ = foco.focar(str(b), pasta, livre=True, ocasiao=False)       # inglês/comprida cai fora
        if tema and foco._plano(tema) not in map(foco._plano, certas):
            certas.append(tema)
    coisa = " ".join(re.findall(r"[^\W\d_]+", str(r.get("coisa") or ""))[:2]).lower()
    ideias = [IDEIAS[int(t.get("id") or 0) % len(IDEIAS)], *([f"anúncio criativo {coisa}"] if coisa else [])]
    return {**r, "buscas": certas[:MAX_BUSCAS], "ideias": ideias}


def _procurar(tema: str, onde: Path, video: bool) -> dict | None:
    from haizen import repertorio
    onde.mkdir(parents=True, exist_ok=True)
    try:
        repertorio._visual("referencias", *tema.split(), "--pasta", str(onde), *(["--video"] if video else []), "--fontes",
                           "pinterest" if video else "pinterest,designi,behance", timeout=420)
        d = json.loads(next(onde.glob("referencias-*.json")).read_text(encoding="utf-8"))
        pins = [p for p in d.get("pinterest") or [] if p.get("arquivo") and Path(p["arquivo"]).is_file()]
        grade = next(onde.glob("ref-pinterest-*.jpg"), None)
        return {"tema": tema, "grade": grade, "pins": pins} if pins and grade else None
    except Exception as e:  # noqa: BLE001
        print(f"[HAIZEN] pesquisa \"{tema}\": {str(e)[:200]}")
        return None


def _escolher(t: dict, pasta: Path, tmp: Path, grades: list[dict], alvo: dict, perguntar, ideia: bool = False) -> list[dict]:
    from haizen import uso
    limite = MAX_IDEIAS if ideia else MAX_ESCOLHIDAS
    prompt = (
        "Você é diretor de arte. Abra com Read cada grade abaixo (cada imagem tem um número no canto) e escolha as referências para a peça do pedido.\n"
        + "\n".join(f"- grade {i}: {g['grade'].as_posix()} (busca: {g['tema']}; {len(g['pins'])} imagens)" for i, g in enumerate(grades, 1))
        + f"\n\nPEDIDO:\n{(t.get('pedido') or '')[:1800]}\n\n"
        + ("" if ideia else f"Tem que ter: {alvo.get('tem_que_ter') or 'o mesmo assunto e o mesmo tipo de peça'}\n"
           f"Não combina: {alvo.get('nao_combina') or 'outro tema, modelo genérico'}\n\n")
        + (f"Aqui o ramo NÃO importa: procure IDEIAS. Escolha de 0 a {limite}, só as que passam em TUDO: 1) a imagem sozinha já diz alguma coisa (dupla leitura, algo que falta, troca de escala, "
           "produto virando letra ou outro objeto, repetição com quebra); 2) limpa, poucos elementos; 3) acabamento de estúdio; 4) a mesma ideia dá para adaptar ao pedido e ao produto do cliente. "
           "Fora: poluída, só bonita sem ideia, foto solta, mockup, texto que explica tudo. Na dúvida, deixe de fora.\n" if ideia else
        f"Escolha de 0 a {limite}, só as que passam em TUDO: 1) mesmo segmento do cliente (a ocasião do pedido conta a favor); 2) é uma peça pronta (post, anúncio, stories), não foto solta, mockup, "
        "tela de site nem folha com vários modelos; 3) acabamento profissional; 4) limpa, com poucos elementos e título legível no celular. Dê preferência às que têm uma ideia visual ou direção de foto fora do comum; descarte o post genérico de modelo pronto e o poluído. "
        "Na dúvida, deixe de fora: referência errada estraga a peça.\n")
        +
        'Responda SÓ com JSON: {"escolhidas": [{"grade": 1, "numero": 3, "pegar": "' + ("qual é a ideia e como ela viraria a peça deste pedido" if ideia else "o que aprender dela: composição, luz, tratamento do produto, hierarquia") + ' (1 frase concreta)", "layout": "o mais parecido entre: ' + ", ".join(MODELOS) + ' (ou vazio)"}]}')
    r = perguntar(prompt, pasta / "fontes", uso.modelo("qualidade") or "sonnet", f"{t['id']} escolha das referências", tmp)
    out, vistos = [], set()
    for x in r.get("escolhidas") or []:
        try:
            g, n = grades[int(x["grade"]) - 1], int(x["numero"])
            if int(x["grade"]) < 1 or n < 1:
                continue
            p = g["pins"][n - 1]
        except (KeyError, IndexError, ValueError, TypeError):
            continue
        if p["arquivo"] not in vistos:
            vistos.add(p["arquivo"])
            out.append({**p, "tema": g["tema"], "pegar": str(x.get("pegar") or "")[:240], "layout": x.get("layout") if x.get("layout") in MODELOS else "", "ideia": ideia})
    return out[:limite]


def preparar(t: dict, pasta: Path, avisar=lambda texto: None, perguntar=_perguntar) -> str:
    """Pesquisa, escolhe e deixa pronto em fontes/referencias. Devolve o trecho do CLAUDE.md."""
    pasta = Path(pasta)
    guardado = pasta / "fontes" / "pesquisa.json"
    if guardado.is_file():                      # o trabalho foi retomado: a pesquisa já está feita
        try:
            return json.loads(guardado.read_text(encoding="utf-8"))["trecho"]
        except (OSError, ValueError, KeyError):
            pass
    if os.environ.get("HAIZEN_PESQUISA_PREVIA", "1") == "0":
        return ""
    from core.data_paths import data_dir
    (pasta / "fontes").mkdir(parents=True, exist_ok=True)
    tmp = Path(data_dir()) / "pesquisa" / str(t["id"])
    shutil.rmtree(tmp, ignore_errors=True)
    try:
        trecho = do_dono(t, pasta, avisar, perguntar)
        if trecho:                               # ele já mostrou o que quer: procurar outras só desvia
            guardado.write_text(json.dumps({"trecho": trecho, "buscas": [], "escolhidas": 0}, ensure_ascii=False), encoding="utf-8")
            return trecho
        avisar("Lendo o pedido para saber o que procurar")
        alvo = definir_buscas(t, pasta, perguntar)
        grades, escolhidas = [], []
        for i, tema in enumerate(alvo["buscas"], 1):
            avisar(f"Procurando referências: {tema}")
            g = _procurar(tema, tmp / str(i), t.get("agente") == "video")
            if g:
                grades.append(g)
            ultima = i == len(alvo["buscas"])
            if grades and (len(grades) == 2 or ultima):
                avisar("Escolhendo só as referências que combinam com o pedido")
                escolhidas = (escolhidas + _escolher(t, pasta, tmp, grades, alvo, perguntar))[:MAX_ESCOLHIDAS]
                grades = []
                if len(escolhidas) >= 3:
                    break
        try:                                     # segunda frente: ideias de qualquer ramo
            grades = []
            for i, tema in enumerate(alvo["ideias"], 1):
                avisar(f"Procurando ideias: {tema}")
                g = _procurar(tema, tmp / f"i{i}", False)
                if g:
                    grades.append(g)
            if grades:
                avisar("Escolhendo as ideias que servem para este pedido")
                escolhidas = escolhidas + _escolher(t, pasta, tmp, grades, alvo, perguntar, ideia=True)
        except Exception as e:  # noqa: BLE001 - sem as ideias, seguem as do segmento
            if type(e).__name__ == "Cancelado":
                raise
            print(f"[HAIZEN] ideias: {str(e)[:200]}")
        trecho = _entregar(pasta, alvo, escolhidas)
        guardado.write_text(json.dumps({"trecho": trecho, "buscas": [*alvo["buscas"], *alvo["ideias"]], "escolhidas": len(escolhidas)}, ensure_ascii=False), encoding="utf-8")
        avisar(f"{sum(not x['ideia'] for x in escolhidas)} referência(s) do segmento e {sum(x['ideia'] for x in escolhidas)} de ideia escolhidas" if escolhidas else "Nenhuma referência boa o bastante: o agente vai procurar também")
        return trecho
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ── as referências que o dono mandou NESTE pedido ───────────────────────────
def anexos_novos(t: dict) -> list[str]:
    """Só as imagens da última leva. Os anexos se acumulam a cada versão, e as antigas confundiam o agente."""
    from haizen import store
    ids = [i for i in json.loads(t.get("anexos") or "[]") if Path(i).suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")]
    ant = store.trabalho(int(t["revisao_de"])) if t.get("revisao_de") else None
    if ant:
        antes = set(json.loads(ant.get("anexos") or "[]"))
        novos = [i for i in ids if i not in antes]
        if novos:
            return novos[-12:]

    def quando(i):
        m = re.match(r"(\d{8}-\d{6})", i)
        return time.mktime(time.strptime(m[1], "%Y%m%d-%H%M%S")) if m else 0
    fim = max(map(quando, ids), default=0)
    return [i for i in ids if fim - quando(i) <= 1800][-12:]


def mandou_referencia(t: dict) -> bool:
    """Revisão com imagens novas e falando em referência: é para refazer naquele estilo, não remendar."""
    from haizen import store
    ant = store.trabalho(int(t["revisao_de"])) if t.get("revisao_de") else None
    antes = set(json.loads((ant or {}).get("anexos") or "[]"))
    return bool(ant and any(i not in antes for i in json.loads(t.get("anexos") or "[]"))
                and re.search(r"\breferencias?\b|\b(?:nesse|neste|desse|deste|nessa|nesta)\s+(?:estilo|nivel|pegada|linha|sentido)\b|\b(?:igual|parecid\w+|tipo|como)\s+(?:a\s+)?(?:ess[ae]s?|est[ae]s?)\b",
                              foco._plano(t.get("ajuste") or "")))


def do_dono(t: dict, pasta: Path, avisar, perguntar) -> str:
    """Olha as imagens da última leva e amarra cada peça a uma referência e a um layout. "" = não há referência nelas."""
    from PIL import Image
    from haizen import uso
    from haizen.central import anexos
    ids = anexos_novos(t)
    if not ids or t.get("agente") == "video":
        return ""
    avisar("Olhando as referências que você mandou")
    onde = pasta / "fontes" / "referencias" / "pedido"
    onde.mkdir(parents=True, exist_ok=True)
    arqs = []
    for i in ids:
        try:
            im = Image.open(anexos.caminho(i)).convert("RGB")
            im.thumbnail((1600, 2000))
            f = onde / f"ref-{len(arqs) + 1:02d}.jpg"
            im.save(f, quality=92)
            arqs.append(f)
        except Exception as e:  # noqa: BLE001 - uma imagem ruim não perde as outras
            print(f"[HAIZEN] referência {i}: {e}")
    if not arqs:
        return ""
    pedido = (t.get("ajuste") or "").strip()
    prompt = (
        "Você é diretor de arte. O dono da agência mandou estas imagens junto com o pedido. Abra CADA uma com Read:\n"
        + "\n".join(f"- {k}: {f.as_posix()}" for k, f in enumerate(arqs, 1))
        + f"\n\nPEDIDO:\n{(t.get('pedido') or '')[:2200]}\n" + (f"\nO QUE ELE DISSE AGORA (vale mais):\n{pedido[:1200]}\n" if pedido else "")
        + "\nLAYOUTS PRONTOS:\n" + "\n".join(f"- {k}: {v}" for k, v in MODELOS.items())
        + "\n\n1) Diga o que é cada imagem: \"referencia\" (peça de outra marca para seguir o estilo), \"produto\" (foto para usar), \"rejeitada\" (peça nossa que ele está criticando) ou \"outro\".\n"
        "2) Liste as peças do pedido (sem repetir por formato) e, para cada uma, escolha a referência dele a seguir e o layout pronto que MAIS se parece com ela. "
        "Espalhe as referências pelas peças: layouts diferentes na mesma série. Se nenhuma referência pedir um layout de catálogo, prefira um de CONCEITO, um diferente para cada peça.\n"
        'Responda SÓ com JSON: {"imagens": [{"n": 1, "tipo": "referencia", "pegar": "o que faz ela funcionar: foto, corte, título, respiro (1 frase concreta)"}], '
        '"pecas": [{"nome": "Kit 02 polos", "referencia": 1, "layout": "kit-duplo", "foto": "que foto do cliente ou do produto pede (1 frase)"}]}')
    try:
        r = perguntar(prompt, pasta / "fontes", uso.modelo("qualidade") or "sonnet", f"{t['id']} referências do dono", onde)
    except Exception as e:  # noqa: BLE001 - sem a leitura, as imagens são tratadas como referência
        print(f"[HAIZEN] leitura das referências: {e}")
        r = {"imagens": [{"n": k, "tipo": "referencia"} for k in range(1, len(arqs) + 1)]}
    info = {int(x["n"]): x for x in r.get("imagens") or [] if str(x.get("n", "")).isdigit() and 1 <= int(x["n"]) <= len(arqs)}
    refs = [k for k, x in info.items() if x.get("tipo") == "referencia"]
    if not refs:
        shutil.rmtree(onde, ignore_errors=True)
        return ""
    from types import SimpleNamespace
    import contextlib
    import io
    from haizen.producao import visual
    with contextlib.redirect_stdout(io.StringIO()):
        visual.prancha(SimpleNamespace(imagens=[str(arqs[k - 1]) for k in refs], saida=str(pasta / "fontes" / "referencias" / "prancha.jpg"), colunas=min(4, len(refs)), largura=1800, legendas=True))
    linhas = [f"- `fontes/referencias/pedido/{arqs[k - 1].name}`: {str(info[k].get('pegar') or 'siga o estilo')[:240]}" for k in refs]
    linhas += [f"- `fontes/referencias/pedido/{arqs[k - 1].name}`: foto enviada para USAR na peça" for k, x in info.items() if x.get("tipo") == "produto"]
    plano = []
    for x in (r.get("pecas") or [])[:14]:
        n = int(x["referencia"]) if str(x.get("referencia", "")).isdigit() else 0
        plano.append(f"- **{str(x.get('nome') or 'peça')[:80]}**: " + (f"siga `{arqs[n - 1].name}`" if n in refs else "siga a mais próxima")
                     + (f", layout `{x['layout']}`" if x.get("layout") in MODELOS else "") + (f". Foto: {str(x['foto'])[:200]}" if x.get("foto") else ""))
    (pasta / "fontes" / "pedido.json").write_text(json.dumps({"referencias": [arqs[k - 1].name for k in refs], "plano": plano}, ensure_ascii=False), encoding="utf-8")
    avisar(f"{len(refs)} referência(s) sua(s) lida(s): cada peça vai seguir uma")
    return ("\n\n## AS REFERÊNCIAS DO DONO PARA ESTE PEDIDO (mandam em tudo)\nEle mandou estas agora. Abra `fontes/referencias/prancha.jpg` e cada uma em tamanho real:\n"
            + "\n".join(linhas) + ("\n\n### Plano das peças\n" + "\n".join(plano) if plano else "")
            + "\n\nCada peça pronta, colocada ao lado da referência dela, tem que parecer do mesmo catálogo: mesmo tipo de foto, mesma escala do produto, mesmo respiro, mesmo peso de título. "
              "Não busque outras referências. Em `00 - Material enviado` há imagens de pedidos ANTIGOS: ignore. Se a memória do cliente ou uma peça antiga pedir outro estilo, vale o destas imagens. "
              "Nunca copie texto, foto ou marca delas.\n")


def tem_do_dono(pasta: Path) -> bool:
    return (Path(pasta) / "fontes" / "pedido.json").is_file()


def _entregar(pasta: Path, alvo: dict, escolhidas: list[dict]) -> str:
    if not escolhidas:
        return ("\n\n## Referências\nO Atlas procurou (" + "; ".join(alvo["buscas"]) + ") e nada serviu. Se houver referências do dono, elas bastam. Senão, faça "
                "até 2 buscas com `referencias` (curtas, literais, em português) e use só o que for do mesmo assunto.\n")
    from types import SimpleNamespace
    import contextlib
    import io
    from haizen.producao import visual
    destino = pasta / "fontes" / "referencias"
    (destino / "escolhidas").mkdir(parents=True, exist_ok=True)
    linhas, arqs = [], []
    for i, p in enumerate(escolhidas, 1):
        f = destino / "escolhidas" / f"{i:02d}.jpg"
        shutil.copyfile(p["arquivo"], f)
        arqs.append(f)
        linhas.append(("- IDEIA " if p.get("ideia") else "- SEGMENTO ") + f"`fontes/referencias/escolhidas/{f.name}` (busca \"{p['tema']}\"): {p['pegar']}" + (f" Layout parecido: {p['layout']}." if p.get("layout") else "") + (f" ({p['link']})" if p.get("link") else ""))
    with contextlib.redirect_stdout(io.StringIO()):
        visual.prancha(SimpleNamespace(imagens=[str(a) for a in arqs], saida=str(destino / "prancha.jpg"), colunas=3, largura=1800, legendas=True))
    return ("\n\n## Referências (já pesquisadas e escolhidas para ESTE pedido)\nAbra `fontes/referencias/prancha.jpg` e depois CADA uma em tamanho real antes de "
            "desenhar:\n" + "\n".join(linhas) + "\nAs de SEGMENTO mostram o nível de foto e acabamento do ramo; as de IDEIA mostram jeitos de a imagem falar sozinha. A sua peça é uma ideia NOVA, "
            "do cliente e do pedido, com esse nível: use o raciocínio, não refaça a peça de ninguém. Em "
            "`fontes/direcao.md`, diga qual é a principal e o que veio dela. Não troque a prancha nem busque outras, a não ser que o dono peça "
            "num recado. As referências do dono (`dono/`), se houver, mandam mais. Nunca copie texto, foto ou marca.\n")


# ── nova versão: ajuste pontual ou recomeço? ────────────────────────────────
RECOMECO = "REFAZER DO ZERO"
_RECRIAR = re.compile(
    r"\brefazer do zero\b|\bdo zero\b|\bref(?:az|aca|aça|azer)\b\s+(?:tudo|todos|todas|(?:os|as|o|a)\s+(?:criativos?|artes?|pecas?|posts?|videos?))|"
    r"\b(?:outr[ao]s?|nov[ao]s?|mais|busc\w+|procur\w+|sem|nenhum[a]?)\s+referencias?\b|\bnao\s+(?:gostei|curti|ficou bom|ficaram bons|faz(?:em)? sentido)\b|"
    r"\b(?:muito|totalmente|bem|tao|ficou|ficaram|estao|esta|sai\w*)\s+(?:muito\s+)?(?:estranh|ruim|ruins|fei[oa]|amador|fraco|generic)\w*|"
    r"\b(?:outr[ao]|nov[ao])\s+(?:conceito|ideia|layout|estilo|proposta|direcao)\b|\bmud\w+\s+tudo\b|\bmais\s+profissiona(?:l|is)\b|"
    r"\bmelhor\w*\s+(?:muito\s+)?(?:a\s+)?(?:qualidade|(?:os|as)\s+(?:criativos|artes|pecas|posts|videos))\b")


def e_recomeco(ajuste: str) -> bool:
    """O dono rejeitou a peça inteira (não um detalhe)? Aí remendar a versão ruim não resolve."""
    return bool(_RECRIAR.search(foco._plano(ajuste)))


def texto_do_recomeco(anterior: dict, ajuste: str) -> str:
    return ("\n\nATENÇÃO: o dono NÃO gostou da versão anterior e quer a peça REFEITA. O que ele disse: " + ajuste.strip() + "\n"
            f"A versão rejeitada está em `{Path(anterior.get('pasta') or '').as_posix()}` só para você ver o que NÃO repetir: não reaproveite conceito, composição, "
            "fundo, foto de banco nem títulos dela. Mantenha só os fatos do pedido (produto, preço, condições, formatos) e a marca. Comece pelas referências.")

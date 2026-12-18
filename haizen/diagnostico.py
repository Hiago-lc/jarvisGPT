"""`sudo jarvis diagnostico` — confere no servidor o que só dá para testar lá.

Drive (montagem + link "Abrir pasta"), motion (HyperFrames renderiza 2 s de verdade; Remotion
instalado), login do Claude, limites, saúde. Não mexe em nada dos clientes: o teste de vídeo é
feito numa pasta temporária fora do Drive e apagado no fim. Não imprime chaves nem tokens.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

OK, FALHA, AVISO = "✔", "✘", "!"


def _linha(sinal: str, titulo: str, detalhe: str = "") -> None:
    print(f"  {sinal} {titulo}" + (f" — {detalhe}" if detalhe else ""))


def _cmd(*args: str, timeout: int = 30) -> tuple[int, str]:
    try:
        r = subprocess.run(list(args), capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
        return r.returncode, ((r.stdout or "") + (r.stderr or "")).strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return -1, str(e)


def drive() -> bool:
    print("\nDrive")
    raiz = Path(os.environ.get("HAIZEN_RAIZ_DRIVE", "/srv/drive"))
    try:
        itens = sorted(x for x in raiz.iterdir() if x.is_dir())
    except OSError as e:
        _linha(FALHA, "montagem", f"{raiz} não abre ({e}). Rode: sudo jarvis drive")
        return False
    _linha(OK, "montagem", f"{len(itens)} pastas na raiz")
    rc, saida = _cmd("rclone", "version")
    _linha(OK if rc == 0 else FALHA, "rclone", saida.splitlines()[0] if saida else "não encontrado")
    from haizen.central import drive_link
    if not drive_link.ativo():
        _linha(FALHA, "link do Drive", "HAIZEN_RAIZ_DRIVE não está no jarvis.env")
        return False
    alvo = next((x for x in itens if x.name.upper() == "CLIENTES"), itens[0] if itens else raiz)
    sub = next((x for x in sorted(alvo.iterdir()) if x.is_dir()), None) if alvo.is_dir() else None
    ok = True
    for teste in [p for p in (alvo, sub) if p]:
        drive_link._CACHE.clear()
        drive_link.ULTIMO_ERRO["texto"] = ""
        try:
            url = drive_link.link(teste)
            nivel = "pasta" if teste == alvo else "subpasta"
            _linha(OK, f"link da {nivel}", url.split("?")[0][:70])
        except Exception as e:
            ok = False
            _linha(FALHA, f"link de {teste.name}", str(e)[:300])
    if not ok:
        rel = alvo.relative_to(raiz).as_posix() if alvo != raiz else ""
        rc, out, err = drive_link._rclone("lsjson", "--stat", drive_link._remoto() + rel)
        saida = (out + "\n" + err).strip()
        print(f"    saída do rclone, código {rc} (para me mandar):")
        for l in (saida or "(vazia)").splitlines()[:15]:
            print("      " + l[:160])
    return ok


def motion(renderizar: bool = True) -> bool:
    print("\nMotion")
    rc, v = _cmd("node", "--version")
    maior = int(v.lstrip("v").split(".")[0]) if rc == 0 and v.startswith("v") else 0
    _linha(OK if maior >= 22 else FALHA, "Node", v or "não instalado" + ("" if maior >= 22 else " (precisa 22+: sudo jarvis skills)"))
    _linha(OK if shutil.which("ffmpeg") else FALHA, "ffmpeg", "" if shutil.which("ffmpeg") else "não instalado")
    from haizen.producao import hyperframes, remotion
    hf = hyperframes.pronto()
    _linha(OK if hf else FALHA, "HyperFrames", str(hyperframes.raiz()) if hf else "não instalado (sudo jarvis skills)")
    _linha(OK if remotion.pronto() else AVISO, "Remotion", "instalado" if remotion.pronto() else "não instalado (opcional)")
    if not (hf and renderizar):
        return hf
    pasta = Path(tempfile.mkdtemp(prefix="atlas-diag-"))
    original = hyperframes.trabalhos
    hyperframes.trabalhos = lambda: pasta          # o teste não toca nos projetos de verdade
    try:
        inicio = time.time()
        proj = hyperframes.criar_projeto("teste-diagnostico", "9:16")
        saida = hyperframes.render(proj, pasta / "teste.mp4", qualidade="draft", fps=24)
        rc, dur = _cmd("ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(saida))
        try:
            segundos = f"{float(dur):.1f} s de vídeo, "
        except ValueError:
            segundos = ""
        _linha(OK, "render de teste", f"{saida.stat().st_size // 1024} KB, {segundos}pronto em {time.time() - inicio:.0f} s")
        return True
    except Exception as e:
        _linha(FALHA, "render de teste", str(e)[:400])
        return False
    finally:
        hyperframes.trabalhos = original
        shutil.rmtree(pasta, ignore_errors=True)


def claude() -> bool:
    print("\nClaude")
    rc, v = _cmd("claude", "--version")
    _linha(OK if rc == 0 else FALHA, "Claude Code", v.splitlines()[0] if v else "não encontrado")
    from haizen import assinatura
    lim = assinatura.limites(forcar=True)
    if lim.get("erro"):
        _linha(FALHA, "limites da assinatura", lim["erro"][:200])
        return False
    s, w = lim.get("sessao") or {}, lim.get("semana") or {}
    _linha(OK, "limites da assinatura", f"sessão {s.get('pct', '?')}% · semana {w.get('pct', '?')}%")
    return rc == 0


def saude() -> bool:
    print("\nSaúde")
    from haizen import vigia
    ok = True
    for _cod, (nome, verificar) in vigia.VERIFICACOES.items():   # roda agora, sem mandar aviso
        try:
            problema = verificar()
        except Exception as e:  # noqa: BLE001
            problema = f"a verificação falhou ({e})"
        ok = ok and not problema
        _linha(FALHA if problema else OK, nome, problema or "")
    return ok


def imagens(liberar: bool = False) -> bool:
    """Fontes de imagem dos criativos: confere as chaves sem gastar (Gemini/OpenAI só consultam o modelo).
    liberar=True tira as pausas de "sem crédito" (rode depois de pôr crédito na conta)."""
    print("\nImagens (fotos de banco e IA)")
    import os as _os
    from haizen.producao import imagens as im
    if liberar:
        soltas = im.liberar()
        _linha(OK, "pausas", "liberadas: " + ", ".join(soltas) if soltas else "nenhuma fonte estava em pausa")
    testes = {
        "gemini": lambda: im._req("GET", "https://generativelanguage.googleapis.com/v1beta/models/"
                                  + _os.environ.get("GEMINI_MODELO_IMAGEM", "gemini-3.1-flash-image"),
                                  cab={"x-goog-api-key": im._chave("gemini")}, timeout=30),
        "openai": lambda: im._req("GET", "https://api.openai.com/v1/models/"
                                  + _os.environ.get("OPENAI_MODELO_IMAGEM", "gpt-image-2.5-flare"),
                                  cab={"Authorization": f"Bearer {im._chave('openai')}"}, timeout=30),
        "cloudflare": lambda: im._req("GET", "https://api.cloudflare.com/client/v4/user/tokens/verify",
                                      cab={"Authorization": f"Bearer {im._chave('cloudflare')}"}, timeout=30),
        "pixabay": lambda: im._pixabay("christmas", "vertical", 3),
        "pexels": lambda: im._pexels("christmas", "vertical", 1),
        "unsplash": lambda: im._unsplash("christmas", "vertical", 1),
    }
    algum = False
    for f, info in im.situacao()["fontes"].items():
        if "pausa" in info["estado"]:
            _linha(AVISO, f, info["estado"][:300] + " (depois de pôr crédito: sudo jarvis diagnostico imagens --liberar)")
            continue
        if not im._chave(f):
            _linha(AVISO, f, f"sem chave ({im.CHAVES[f]} em /etc/jarvis/jarvis.env)")
            continue
        try:
            testes[f]()
            _linha(OK, f, "chave aceita" + (f", {info['mes']} imagens neste mês" if info["mes"] is not None else ""))
            algum = True
        except im.FalhaFonte as e:
            _linha(FALHA, f, str(e)[:300])
    s = im.situacao()
    _linha(OK if algum else AVISO, "IA no mês", f"{s['ia_no_mes']} de {s['teto_ia_mes']} (HAIZEN_IMAGENS_IA_MES)")
    return True          # sem fonte de imagem o Atlas ainda funciona (usa só o material do cliente)


def main(argv: list[str] | None = None) -> int:
    import sys
    args = sys.argv[1:] if argv is None else argv
    print("Atlas — diagnóstico do servidor")
    resultados = []
    if not args or "drive" in args:
        resultados.append(drive())
    if not args or "motion" in args:
        resultados.append(motion(renderizar="--rapido" not in args))
    if not args or "claude" in args:
        resultados.append(claude())
    if not args or "imagens" in args:
        resultados.append(imagens(liberar="--liberar" in args))
    if not args or "saude" in args:
        resultados.append(saude())
    print("\nTudo certo." if all(resultados) else "\nHá itens com ✘ acima. Me mande essa saída que eu resolvo.")
    return 0 if all(resultados) else 1


if __name__ == "__main__":
    raise SystemExit(main())

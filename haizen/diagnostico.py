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


def mercado() -> bool:
    print("\nSala de Trade")
    from haizen.trade import dados
    try:
        v = dados.binance("/klines", {"symbol": "BTCBRL", "interval": "1m", "limit": 1})
        _linha(OK, "Binance (day trade)", f"BTC a R$ {float(v[-1][4]):,.0f} via {dados._BINANCE_OK['host'].split('/')[2]}".replace(",", "."))
        ok = True
    except dados.SemDados as e:
        _linha(FALHA, "Binance (day trade)", str(e))
        ok = False
    _linha(OK if dados.tem_token() else AVISO, "brapi (swing B3)", "chave salva" if dados.tem_token() else "sem chave (Trade → Swing → salvar token)")
    return ok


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
    if not args or "trade" in args:
        resultados.append(mercado())
    if not args or "saude" in args:
        resultados.append(saude())
    print("\nTudo certo." if all(resultados) else "\nHá itens com ✘ acima. Me mande essa saída que eu resolvo.")
    return 0 if all(resultados) else 1


if __name__ == "__main__":
    raise SystemExit(main())

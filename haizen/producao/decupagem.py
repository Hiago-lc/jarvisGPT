"""Decupagem de um vídeo de referência: onde estão os cortes, quanto dura cada cena e um quadro de
cada uma (início e meio), numa prancha com os tempos. É o que o agente estuda antes de criar um
motion "no nível da referência": a estrutura, o ritmo e a técnica de cada cena."""
from __future__ import annotations

import re
import subprocess
import tempfile
from pathlib import Path


def _ffmpeg() -> str:
    from haizen.producao.ferramentas import ffmpeg
    return ffmpeg()


def duracao(video: Path) -> float:
    r = subprocess.run([_ffmpeg(), "-hide_banner", "-i", str(video)], capture_output=True, text=True,
                       stdin=subprocess.DEVNULL)
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", r.stderr or "")
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0.0


def _amostras(video: Path, fps: int = 10):
    import numpy as np
    r = subprocess.run([_ffmpeg(), "-v", "error", "-i", str(video), "-an", "-vf", f"fps={fps},scale=64:64,format=gray",
                        "-f", "rawvideo", "-"], capture_output=True, stdin=subprocess.DEVNULL, timeout=900)
    d = np.frombuffer(r.stdout, np.uint8)
    n = d.size // (64 * 64)
    return d[: n * 64 * 64].reshape(n, 64, 64).astype(np.float32)


def cortes(video: Path, limiar: float = 0.3, minimo: float = 0.8) -> list[float]:
    """Instantes (s) em que a imagem virou outra coisa. Motion bom quase não tem corte seco (são fusões,
    máscaras, morphs), então em vez de detectar corte compara cada quadro com o 1º da cena: quando ficou
    diferente o bastante e assim continuou, começou uma cena nova (um "beat" visual)."""
    fps = 10
    q = _amostras(video, fps)
    if len(q) < 2:
        return []
    import numpy as np
    t_lim = 60.0 * limiar                         # 0.3 -> diferença média de 18 (em 255)
    ancora, out, i = q[0], [], 1
    while i < len(q):
        if np.abs(q[i] - ancora).mean() > t_lim:
            fim = min(len(q), i + 3)
            if all(np.abs(q[k] - ancora).mean() > t_lim for k in range(i, fim)):
                t = i / fps
                if not out or t - out[-1] >= minimo:
                    out.append(t)
                ancora = q[min(len(q) - 1, i + 2)]   # a cena nova já assentada
                i += 3
                continue
        i += 1
    return out


def cenas(video: Path, limiar: float = 0.3) -> list[tuple[float, float]]:
    dur = duracao(video)
    marcas = [0.0] + [t for t in cortes(video, limiar) if 0.2 < t < dur - 0.2] + [dur]
    return [(marcas[i], marcas[i + 1]) for i in range(len(marcas) - 1) if marcas[i + 1] - marcas[i] > 0.05]


def _quadro(video: Path, t: float, destino: Path, largura: int = 360) -> bool:
    r = subprocess.run([_ffmpeg(), "-y", "-loglevel", "error", "-ss", f"{max(0.0, t):.3f}", "-i", str(video),
                        "-frames:v", "1", "-vf", f"scale={largura}:-2", str(destino)],
                       stdin=subprocess.DEVNULL, capture_output=True)
    return r.returncode == 0 and destino.is_file()


def decupar(video: Path, saida: Path, limiar: float = 0.3, max_cenas: int = 40) -> str:
    """Gera a prancha (cada linha: início e meio da cena, com tempo e duração) e devolve o roteiro em texto."""
    from PIL import Image, ImageDraw
    lista = cenas(video, limiar)
    if len(lista) > max_cenas:                    # vídeo com cortes demais: amostra uniformemente
        passo = len(lista) / max_cenas
        lista = [lista[int(i * passo)] for i in range(max_cenas)]
    if not lista:
        return "não consegui ler o vídeo"
    with tempfile.TemporaryDirectory() as tmp:
        linhas = []
        for i, (a, b) in enumerate(lista):
            par = []
            for k, t in enumerate((a + min(0.15, (b - a) / 4), (a + b) / 2)):
                f = Path(tmp) / f"c{i:03d}-{k}.jpg"
                if _quadro(video, t, f):
                    par.append(Image.open(f).convert("RGB"))
            if par:
                linhas.append((i, a, b, par))
        if not linhas:
            return "não consegui extrair quadros do vídeo"
        w, h = linhas[0][3][0].size
        colunas = 4                                # 2 cenas por linha (início + meio de cada)
        etiqueta = 22
        n_linhas = (len(linhas) + 1) // 2
        folha = Image.new("RGB", (colunas * w + 5 * 6, n_linhas * (h + etiqueta) + (n_linhas + 1) * 6), "#111")
        d = ImageDraw.Draw(folha)
        for j, (i, a, b, par) in enumerate(linhas):
            lin, lado = divmod(j, 2)
            y = 6 + lin * (h + etiqueta + 6)
            x0 = 6 + lado * 2 * (w + 6)
            d.text((x0 + 2, y + 3), f"cena {i + 1}  {a:.1f}s - {b:.1f}s  ({b - a:.1f}s)", fill="#e8ff6a")
            for k, im in enumerate(par):
                folha.paste(im.resize((w, h)), (x0 + k * (w + 6), y + etiqueta))
        saida.parent.mkdir(parents=True, exist_ok=True)
        folha.save(saida, quality=88)
    duracoes = [b - a for _, a, b, _ in linhas]
    media = sum(duracoes) / len(duracoes)
    texto = [f"Prancha: {saida}", f"{len(lista)} cenas em {lista[-1][1]:.1f}s · duração média {media:.1f}s "
             f"(mín {min(duracoes):.1f}s, máx {max(duracoes):.1f}s)", "Cenas:"]
    texto += [f"  {i + 1:2d}. {a:5.1f}s–{b:5.1f}s ({b - a:.1f}s)" for i, a, b, _ in linhas]
    texto.append("Abra a prancha com Read e escreva em fontes/decupagem.md, para CADA cena: o que acontece, a "
                 "técnica (construção de logo, máscara, tipo gigante, câmera, mockup, foto...), escala do elemento "
                 "principal e o tipo de transição. Seu roteiro parte desta estrutura.")
    return "\n".join(texto)

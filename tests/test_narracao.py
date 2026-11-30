import json
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch

from haizen.producao import ferramentas as f

TEM_FFMPEG = bool(shutil.which("ffmpeg"))


def _som(caminho: Path, segundos: float, freq: int = 300) -> None:
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"sine=f={freq}:d={segundos}",
                    str(caminho)], check=True)


def _video(caminho: Path, segundos: float) -> None:
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"color=c=blue:s=320x568:d={segundos}",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(caminho)], check=True)


def _dur(caminho: Path) -> float:
    return f._duracao(caminho) or 0


class RoteiroTests(unittest.TestCase):
    def test_marcacoes_nao_sao_lidas(self):
        texto = "# Roteiro\n[CENA 1] Bem-vindo à HAIZEN. (pausa)\n\n[CENA 2] Chama no direct!"
        self.assertEqual(f._texto_roteiro(texto), "Bem-vindo à HAIZEN.\nChama no direct!")

    def test_le_arquivo_txt(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "roteiro.txt"
            p.write_text("Olá, mundo.", encoding="utf-8")
            self.assertEqual(f._texto_roteiro(str(p)), "Olá, mundo.")


@unittest.skipUnless(TEM_FFMPEG, "sem ffmpeg")
class NarrarTests(unittest.TestCase):
    def test_grava_mp3_tempos_e_srt(self):
        with tempfile.TemporaryDirectory() as d:
            amostra = Path(d) / "amostra.mp3"
            _som(amostra, 2)
            dados = amostra.read_bytes()
            pedidos = {}

            class Communicate:
                def __init__(self, texto, voz, boundary=None, rate="+0%", pitch="+0Hz"):
                    pedidos.update(texto=texto, voz=voz, boundary=boundary, rate=rate)

                async def stream(self):
                    yield {"type": "WordBoundary", "offset": 1_000_000, "duration": 4_000_000, "text": "Olá"}
                    yield {"type": "audio", "data": dados}
                    yield {"type": "WordBoundary", "offset": 6_000_000, "duration": 5_000_000, "text": "mundo"}

            falso = types.SimpleNamespace(Communicate=Communicate)
            with patch.dict(sys.modules, {"edge_tts": falso}):
                f.narrar(Namespace(texto="[CENA] Olá mundo", saida=str(Path(d) / "narracao.mp3"),
                                   voz="feminina", velocidade="+5%", tom="+0Hz"))
            self.assertEqual(pedidos["texto"], "Olá mundo")
            self.assertEqual(pedidos["voz"], "pt-BR-FranciscaNeural")
            self.assertEqual(pedidos["boundary"], "WordBoundary")
            palavras = json.loads((Path(d) / "narracao.json").read_text(encoding="utf-8"))
            self.assertEqual(palavras[0], {"texto": "Olá", "ini": 0.1, "fim": 0.5})
            self.assertEqual(palavras[1]["texto"], "mundo")
            self.assertTrue((Path(d) / "narracao.srt").read_text(encoding="utf-8").strip())
            self.assertGreater(_dur(Path(d) / "narracao.mp3"), 1.5)


@unittest.skipUnless(TEM_FFMPEG, "sem ffmpeg")
class MixarTests(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        _video(self.d / "v.mp4", 4)
        _som(self.d / "voz.mp3", 2.5, 300)
        _som(self.d / "musica.mp3", 1.5, 600)   # curta: precisa entrar em loop

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def _mixar(self, saida, **kw):
        base = dict(video=str(self.d / "v.mp4"), saida=str(self.d / saida), narracao="", musica="",
                    volume_musica=0.18, atraso=0.3, manter_audio=False, estender=False)
        base.update(kw)
        f.mixar(Namespace(**base))
        return self.d / saida

    def test_voz_e_musica_em_loop_ate_o_fim_do_video(self):
        out = self._mixar("a.mp4", narracao=str(self.d / "voz.mp3"), musica=str(self.d / "musica.mp3"))
        self.assertAlmostEqual(_dur(out), 4, delta=0.2)
        self.assertTrue(f._tem_audio(out))

    def test_voz_mais_longa_estende_o_video(self):
        _som(self.d / "longa.mp3", 6)
        out = self._mixar("b.mp4", narracao=str(self.d / "longa.mp3"), estender=True)
        self.assertGreater(_dur(out), 6.2)

    def test_sem_narracao_nem_musica_recusa(self):
        with self.assertRaises(SystemExit):
            self._mixar("c.mp4")

    def test_filtro_tem_ducking_so_com_voz_e_musica(self):
        com, _ = f.filtro_mixagem(dur=10, narracao=True, musica=True, original=False, volume_musica=0.2,
                                  atraso=0.5, i_narr=1, i_mus=2)
        sem, _ = f.filtro_mixagem(dur=10, narracao=False, musica=True, original=False, volume_musica=1,
                                  atraso=0, i_narr=-1, i_mus=1)
        self.assertIn("sidechaincompress", com)
        self.assertIn("adelay=500|500", com)
        self.assertNotIn("sidechaincompress", sem)
        self.assertIn("loudnorm=I=-14", sem)


class TrilhasTests(unittest.TestCase):
    def test_lista_por_clima(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "animada").mkdir()
            (Path(d) / "animada" / "verao.mp3").write_bytes(b"x")
            (Path(d) / "calma.mp3").write_bytes(b"x")
            (Path(d) / "nota.txt").write_text("x")
            with patch.dict("os.environ", {"HAIZEN_TRILHAS": d}):
                self.assertEqual(f.pasta_trilhas(), Path(d))
                self.assertEqual(len(f._lista_trilhas(f.pasta_trilhas())), 2)


if __name__ == "__main__":
    unittest.main()

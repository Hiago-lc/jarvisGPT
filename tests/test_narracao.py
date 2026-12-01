import json
import os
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
                                   voz="feminina", velocidade="+5%", tom="+0Hz", motor="simples",
                                   modelo="", estabilidade=0.45, estilo=0.25))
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


class ElevenLabsTests(unittest.TestCase):
    def test_palavras_dos_caracteres(self):
        al = {"characters": list("Olá, mundo!"),
              "character_start_times_seconds": [i * 0.1 for i in range(11)],
              "character_end_times_seconds": [i * 0.1 + 0.1 for i in range(11)]}
        p = f.palavras_dos_caracteres(al)
        self.assertEqual([w["texto"] for w in p], ["Olá,", "mundo!"])
        self.assertEqual(p[0]["ini"], 0.0)
        self.assertAlmostEqual(p[1]["ini"], 0.5)
        self.assertAlmostEqual(p[1]["fim"], 1.1)

    def test_velocidade(self):
        self.assertAlmostEqual(f._velocidade_eleven("+10%"), 1.1)
        self.assertEqual(f._velocidade_eleven("-50%"), 0.7)
        self.assertEqual(f._velocidade_eleven("+0%"), 1.0)

    def test_escolhe_voz_por_genero_preferindo_as_proprias(self):
        lista = [{"voice_id": "a" * 20, "name": "Adam", "category": "premade", "labels": {"gender": "male"}},
                 {"voice_id": "b" * 20, "name": "Locutor HAIZEN", "category": "cloned", "labels": {"gender": "male"}},
                 {"voice_id": "c" * 20, "name": "Ana", "category": "professional", "labels": {"gender": "female"}}]
        with patch.object(f, "_eleven_vozes", return_value=lista), patch.dict("os.environ", {}, clear=False):
            for k in ("ELEVENLABS_VOZ", "ELEVENLABS_VOZ_MASCULINA", "ELEVENLABS_VOZ_FEMININA"):
                os.environ.pop(k, None)
            self.assertEqual(f._eleven_voz("masculina")[1], "Locutor HAIZEN")
            self.assertEqual(f._eleven_voz("ana")[0], "c" * 20)
            with patch.dict("os.environ", {"ELEVENLABS_VOZ_FEMININA": "Ana"}):
                self.assertEqual(f._eleven_voz("feminina")[1], "Ana")
            with self.assertRaises(SystemExit):
                f._eleven_voz("Inexistente")

    @unittest.skipUnless(TEM_FFMPEG, "sem ffmpeg")
    def test_narrar_com_elevenlabs(self):
        import base64
        with tempfile.TemporaryDirectory() as d:
            amostra = Path(d) / "a.mp3"
            _som(amostra, 1.5)
            resp = {"audio_base64": base64.b64encode(amostra.read_bytes()).decode(),
                    "alignment": {"characters": list("Oi gente"),
                                  "character_start_times_seconds": [i * 0.1 for i in range(8)],
                                  "character_end_times_seconds": [i * 0.1 + 0.1 for i in range(8)]}}
            pedidos = []

            def falso(caminho, corpo=None, timeout=180):
                pedidos.append((caminho, corpo))
                return resp
            a = Namespace(texto="Oi gente", saida=str(Path(d) / "n.mp3"), voz="x" * 20, velocidade="+0%",
                          tom="+0Hz", motor="auto", modelo="", estabilidade=0.45, estilo=0.25)
            with patch.dict("os.environ", {"ELEVENLABS_API_KEY": "teste"}), \
                    patch.object(f, "_eleven", side_effect=falso), patch.object(f, "_eleven_vozes", return_value=[]):
                f.narrar(a)
            caminho, corpo = pedidos[-1]
            self.assertIn("/with-timestamps", caminho)
            self.assertEqual(corpo["model_id"], "eleven_multilingual_v2")
            palavras = json.loads((Path(d) / "n.json").read_text(encoding="utf-8"))
            self.assertEqual([w["texto"] for w in palavras], ["Oi", "gente"])


class VozBrasileiraTests(unittest.TestCase):
    def test_prefere_sotaque_brasileiro_e_aceita_nome_curto(self):
        lista = [{"voice_id": "a" * 20, "name": "Jax Meridian", "category": "professional",
                  "labels": {"gender": "male", "accent": "american"}},
                 {"voice_id": "b" * 20, "name": "Gabriel - Shorts & Reels", "category": "professional",
                  "labels": {"gender": "male", "accent": "brazilian"}}]
        with patch.object(f, "_eleven_vozes", return_value=lista):
            for k in ("ELEVENLABS_VOZ", "ELEVENLABS_VOZ_MASCULINA"):
                os.environ.pop(k, None)
            self.assertEqual(f._eleven_voz("masculina")[0], "b" * 20)
            self.assertEqual(f._eleven_voz("gabriel")[0], "b" * 20)


class SegredoForaDoDriveTests(unittest.TestCase):
    def test_chave_nao_vai_para_pasta_do_cliente_nem_para_o_agente(self):
        from haizen import executor
        with tempfile.TemporaryDirectory() as dados, tempfile.TemporaryDirectory() as pasta, \
                patch.dict("os.environ", {"ELEVENLABS_API_KEY": "segredo123", "JARVIS_DATA_DIR": dados}):
            arq = executor._config_mcp_producao(Path(pasta))
            self.assertNotIn(pasta, str(arq))
            self.assertIn("segredo123", arq.read_text(encoding="utf-8"))
            self.assertFalse(any("segredo123" in p.read_text(errors="ignore")
                                 for p in Path(pasta).rglob("*") if p.is_file()))
            self.assertNotIn("ELEVENLABS_API_KEY", executor._ambiente_assinatura())
            self.assertNotIn("ELEVENLABS_API_KEY", executor.env_mcp(executor.MCP_PRODUCAO))


class QuedaParaVozSimplesTests(unittest.TestCase):
    @unittest.skipUnless(TEM_FFMPEG, "sem ffmpeg")
    def test_falha_da_elevenlabs_nao_deixa_o_video_sem_voz(self):
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as d:
            amostra = Path(d) / "a.mp3"
            _som(amostra, 1)

            def edge(texto, a, saida):
                saida.write_bytes(amostra.read_bytes())
                return "pt-BR-AntonioNeural (voz simples)", [{"texto": "Oi", "ini": 0.0, "fim": 0.3}]
            a = Namespace(texto="Oi", saida=str(Path(d) / "n.mp3"), voz="Gabriel", velocidade="+0%", tom="+0Hz",
                          motor="auto", modelo="", estabilidade=0.45, estilo=0.25)
            buf = io.StringIO()
            with patch.dict("os.environ", {"ELEVENLABS_API_KEY": "x"}), \
                    patch.object(f, "_narrar_eleven", side_effect=SystemExit("ERRO: sem créditos")), \
                    patch.object(f, "_narrar_edge", side_effect=edge), contextlib.redirect_stdout(buf):
                f.narrar(a)
            self.assertIn("AVISO: a ElevenLabs falhou", buf.getvalue())
            self.assertIn("sem créditos", buf.getvalue())
            self.assertTrue((Path(d) / "n.mp3").is_file())


class LegendaLegivelTests(unittest.TestCase):
    def test_blocos_param_na_frase_e_duram_o_bastante(self):
        ws = "Já decidiu qual será o seu presente de Natal, e o da sua família, este ano?".split()
        pal = [{"texto": w, "ini": i * 0.3, "fim": i * 0.3 + 0.28} for i, w in enumerate(ws)]
        grupos = f.agrupar_legenda(pal, 4)
        textos = [" ".join(x["texto"] for x in g) for g in grupos]
        self.assertIn("o seu presente de Natal,", textos)
        self.assertIn("e o da sua família,", textos)
        self.assertTrue(all(g[-1]["fim"] - g[0]["ini"] >= 0.85 for g in grupos[:-1]))
        self.assertTrue(all(len(g) <= 6 for g in grupos))
        self.assertEqual(sum(len(g) for g in grupos), len(pal))

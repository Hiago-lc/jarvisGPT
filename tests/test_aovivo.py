"""Ao vivo: os passos do agente e as versões da peça, sem atrapalhar o trabalho."""
import json
import os
import re
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from PIL import Image


class AoVivoTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.p = Path(self.dir.name)
        self.pasta = self.p / "trabalho 1"
        (self.pasta / "fontes" / "referencias").mkdir(parents=True)
        self.t = {"id": 5, "agente": "criativos", "status": "executando", "pasta": str(self.pasta), "cliente_id": None, "titulo": "Post", "pedido": "x"}
        from haizen import aovivo, store
        self.a = aovivo
        aovivo._TRAB.clear()
        aovivo._OLHANDO.clear()
        self.ps = [patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.p / "cc")}), patch("core.data_paths.data_dir", return_value=self.dir.name),
                   patch.object(store, "trabalho", side_effect=lambda i: self.t if int(i) == 5 else None)]
        for x in self.ps:
            x.start()

    def tearDown(self):
        for x in reversed(self.ps):
            x.stop()
        self.dir.cleanup()

    def _img(self, nome, cor, idade=0):
        f = self.pasta / nome
        Image.new("RGB", (400, 500), cor).save(f)
        if idade:
            os.utime(f, (time.time() - idade,) * 2)
        return f

    def _conversa(self, *linhas, pasta=None, fim="\n"):
        d = self.p / "cc" / "projects" / re.sub(r"[^a-zA-Z0-9]", "-", str((pasta or self.pasta).resolve()))
        d.mkdir(parents=True, exist_ok=True)
        with open(d / "s.jsonl", "a", encoding="utf-8") as f:
            f.write("\n".join(json.dumps(x) for x in linhas) + fim)

    def _uso(self, nome, ident, **ent):
        return {"type": "assistant", "timestamp": datetime.now(timezone.utc).isoformat(), "message": {"content": [{"type": "tool_use", "id": ident, "name": nome, "input": ent}]}}

    def _fim(self, ident):
        return {"type": "user", "timestamp": datetime.now(timezone.utc).isoformat(), "message": {"content": [{"type": "tool_result", "tool_use_id": ident, "content": "chave=SEGREDO"}]}}

    def _olhar(self, vezes=2):
        for _ in range(vezes):
            self.a.olhar(5, self.pasta)

    def test_cada_versao_do_mesmo_arquivo_vira_um_quadro(self):
        self._img("antiga.png", "blue", idade=600)
        self.a._estado(5)["inicio"] = time.time()
        self._img("post.png", "red")
        self._olhar(1)
        self.assertEqual(self.a.ver(5)["quadros"], [])                 # ainda pode estar sendo gravado
        self._olhar(1)
        self._img("post.png", "green")
        self._olhar()
        self._img("post.png", "green")                                 # exportou igual: não repete
        self._olhar()
        self._img("fontes/referencias/r.png", "white")
        self._img("fontes/kit-da-marca.jpg", "pink")
        self._olhar()
        q = self.a.ver(5)["quadros"]
        self.assertEqual([(x["nome"], x["versao"], x["papel"]) for x in q],
                         [("post.png", 1, "peca"), ("post.png", 2, "peca"), ("fontes/referencias/r.png", 1, "referencia")])
        self.assertTrue(self.a.quadro(5, q[1]["n"]).is_file())
        self.a._TRAB.clear()                                           # o Atlas reiniciou: a sequência continua lá
        self.assertEqual(len(self.a.ver(5)["quadros"]), 3)

    def test_arquivo_pela_metade_nao_quebra(self):
        self.a._estado(5)["inicio"] = time.time()
        (self.pasta / "post.png").write_bytes(b"\x89PNG incompleto")
        self._olhar(3)
        self._img("post.png", "red")
        self._olhar(3)
        self.assertEqual(len(self.a.ver(5)["quadros"]), 1)

    def test_passos_plano_e_agora(self):
        self.a._estado(5)["inicio"] = time.time()
        self._conversa(self._uso("TodoWrite", "a", todos=[{"content": "Conceito", "status": "completed"}, {"content": "Arte", "status": "in_progress"}]),
                       self._uso("Write", "b", file_path="/x/fontes/direcao.md", content="nada"), self._fim("b"),
                       self._uso("mcp__producao__render", "c", saida="post.png"))
        v = self.a.ver(5)
        self.assertEqual([p["texto"] for p in v["passos"]], ["Definindo o conceito", "Renderizando a peça: post.png"])
        self.assertEqual(v["agora"]["texto"], "Renderizando a peça: post.png")
        self.assertEqual([x["s"] for x in v["plano"]], ["completed", "in_progress"])
        self._conversa(self._fim("c"))
        v = self.a.ver(5)
        self.assertEqual(v["agora"]["texto"], "Pensando no próximo passo")
        self.assertNotIn("SEGREDO", json.dumps(v))                     # saída de ferramenta nunca vai para a tela

    def test_linha_pela_metade_e_conversa_antiga(self):
        e = self.a._estado(5)
        e["inicio"] = time.time()
        velho = self._uso("WebSearch", "v", query="antigo")
        velho["timestamp"] = "2026-01-01T00:00:00Z"
        self._conversa(velho)
        inteira = json.dumps(self._uso("WebSearch", "n", query="pousada"))
        d = next((self.p / "cc" / "projects").glob("*")) / "s.jsonl"
        with open(d, "a") as f:
            f.write(inteira[:40])
        self.assertEqual(self.a.ver(5)["passos"], [])
        with open(d, "a") as f:
            f.write(inteira[40:] + "\n")
        self.assertEqual([p["texto"] for p in self.a.ver(5)["passos"]], ["Pesquisando: pousada"])

    def test_diretor_aparece_separado(self):
        self.a._estado(5)["inicio"] = time.time()
        self._conversa(self._uso("Read", "q", file_path="/x/post.png"), pasta=self.pasta / "fontes")
        self.assertEqual(self.a.ver(5)["agora"]["quem"], "diretor")

    def test_acompanhar_pega_o_final_e_nao_engole_erro(self):
        with patch.object(self.a, "INTERVALO", 0.1):
            with self.a.acompanhar(self.t):
                self._img("post.png", "red")
            self.assertEqual(len(self.a.ver(5)["quadros"]), 1)
            with self.assertRaises(RuntimeError), self.a.acompanhar(self.t):
                raise RuntimeError("do agente")
        with patch.object(self.a, "_estado", side_effect=OSError("disco cheio")):
            with self.a.acompanhar(self.t):
                ok = True
        self.assertTrue(ok)

    def test_rascunho_do_html_so_com_alguem_olhando(self):
        e = self.a._estado(5)
        e["inicio"] = time.time()
        (self.pasta / "fontes" / "post.html").write_text("<style>body{width:1080px;height:1350px}</style>")
        self._olhar()
        with patch.object(self.a.subprocess, "run") as run:
            self.a.fotografar_html(5, self.pasta)
            run.assert_not_called()
            self.a.ver(5)
            run.side_effect = lambda args, **k: Image.new("RGB", (1080, 1350), "red").save(args[4])
            with patch.dict(os.environ, {"PEXELS_API_KEY": "x"}):
                self.a.fotografar_html(5, self.pasta)
        self.assertEqual(run.call_args[0][0][-3:], ["1080", "--altura", "1350"])
        self.assertNotIn("PEXELS_API_KEY", run.call_args[1]["env"])
        self.assertEqual(self.a.ver(5)["quadros"][0]["tipo"], "rascunho")
        (self.pasta / "fontes" / "post.html").write_text("<b>novo</b>")
        self._img("post.png", "green")
        self._olhar()
        e["html_em"] = 0
        with patch.object(self.a.subprocess, "run") as run:            # o render já saiu
            self.a.fotografar_html(5, self.pasta)
            run.assert_not_called()

    def test_quadro_inexistente(self):
        with self.assertRaises(KeyError):
            self.a.quadro(5, 99)
        with self.assertRaises(KeyError):
            self.a.ver(77)


if __name__ == "__main__":
    unittest.main()

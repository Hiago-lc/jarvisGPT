"""Pesquisa obrigatória antes do agente, recomeço de peça rejeitada e fotos de banco no lugar certo."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from haizen import pesquisa
from haizen.producao import ferramentas, foco


class PesquisaTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.p = Path(self.d.name) / "trab"
        self.p.mkdir()
        self.t = {"id": 3, "agente": "criativos", "pedido": "Criativo de natal para a loja, polos por R$ 398", "titulo": "Natal", "cliente_id": None}
        self.dd = patch("core.data_paths.data_dir", return_value=self.d.name)
        self.dd.start()
        self.buscas, self.perguntas = [], []

    def tearDown(self):
        self.dd.stop()
        self.d.cleanup()

    def _visual(self, cmd, *a, **k):
        onde = Path(a[a.index("--pasta") + 1])
        tema = " ".join(a[:a.index("--pasta")])
        self.buscas.append(tema)
        pins = []
        for i in range(1, 7):
            f = onde / f"pin-{i}.jpg"
            Image.new("RGB", (400, 500), (i * 30, 0, 0)).save(f)
            pins.append({"arquivo": str(f), "link": f"https://pin/{i}"})
        Image.new("RGB", (900, 900)).save(onde / "ref-pinterest-x.jpg")
        (onde / "referencias-x.json").write_text(json.dumps({"pinterest": pins}))
        return ""

    def _perguntar(self, *respostas):
        fila = list(respostas)

        def f(prompt, pasta, modelo, ref, ler=None):
            self.perguntas.append(prompt)
            r = fila.pop(0)
            if isinstance(r, Exception):
                raise r
            return r
        return f

    def _rodar(self, *respostas):
        self.passos = []
        with patch("haizen.repertorio._visual", side_effect=self._visual):
            return pesquisa.preparar(self.t, self.p, self.passos.append, self._perguntar(*respostas))

    def test_so_as_escolhidas_entram(self):
        txt = self._rodar({"buscas": ["criativo de natal", "menswear christmas sale ad", "criativo loja masculina"]},
                          {"escolhidas": [{"grade": 1, "numero": 2, "pegar": "luz quente"}, {"grade": 2, "numero": 5, "pegar": "preço grande"},
                                          {"grade": 2, "numero": 1, "pegar": "x"}, {"grade": 9, "numero": 1}, {"grade": 1, "numero": 99}, {"grade": 0, "numero": 1}]}, {})
        self.assertEqual(self.buscas, ["criativo de natal", "criativo loja masculina"])
        refs = self.p / "fontes" / "referencias"
        self.assertEqual(sorted(f.name for f in (refs / "pedido").iterdir()), ["ref-01.jpg", "ref-02.jpg", "ref-03.jpg"])
        self.assertTrue((refs / "prancha.jpg").is_file())
        self.assertIn("luz quente", txt)
        self.assertFalse((Path(self.d.name) / "pesquisa" / "3").exists())
        self.assertIn("Procurando referências: criativo de natal", self.passos)
        self.assertEqual(self._rodar(), txt)                            # retomado: não pesquisa de novo

    def test_poucas_boas_tenta_a_terceira_busca(self):
        self._rodar({"buscas": ["criativo de natal", "post natal", "anuncio natal loja"]}, {"escolhidas": [{"grade": 1, "numero": 1}]},
                    {"escolhidas": [{"grade": 1, "numero": 2}, {"grade": 1, "numero": 3}]}, {})
        self.assertEqual(len(self.buscas), 3)
        self.assertEqual(len(list((self.p / "fontes/referencias/pedido").iterdir())), 3)

    def test_sem_claude_usa_a_ocasiao_e_nada_bom_avisa(self):
        txt = self._rodar(RuntimeError("limite"), {"escolhidas": []})
        self.assertEqual(self.buscas, ["criativo de natal"])
        self.assertIn("layouts de catálogo", txt)

    def test_junta_as_aprovadas_com_as_boas_da_internet(self):
        f = Path(self.d.name) / "casa.jpg"
        Image.new("RGB", (600, 800), (9, 90, 9)).save(f)
        casa = {"id": 5, "cliente_id": 7, "tipo": "post", "status": "pronta", "arquivos": [str(f)], "nota": "polo frente e costas", "usos": 0, "ultimo_uso": 0, "link": ""}
        self.t["cliente_id"] = 7
        with patch("haizen.repertorio.listar", return_value=[casa]), patch("haizen.repertorio._mudar") as mudar, \
                patch("haizen.store.cliente_por_id", return_value={"id": 7, "nome": "Loja"}):
            txt = self._rodar({"buscas": ["moda masculina"]}, {"escolhidas": [{"grade": 1, "numero": 2, "pegar": "close do tecido"}]},
                              {"imagens": [], "pecas": [{"nome": "Feed", "referencia": 2, "layout": "mosaico"}]})
        self.assertIn("RÉGUA DE GOSTO", self.perguntas[1])               # as aprovadas filtram o que vem da internet
        self.assertIn("polo frente e costas", self.perguntas[2])
        self.assertIn("close do tecido", self.perguntas[2])
        self.assertIn("siga `ref-02.jpg`, layout `mosaico`", txt)        # e ele tem liberdade de ficar com a da internet
        self.assertEqual(mudar.call_args.kwargs["usos"], 1)

    def test_recomeco_ou_ajuste(self):
        for t in ("REFAZER DO ZERO. x", "busque outras referências", "os criativos ficaram muito estranhos", "não gostei", "refaça os criativos", "quero outro conceito",
                  "melhore a qualidade dos criativos", "ele não buscou nenhuma referência"):
            self.assertTrue(pesquisa.e_recomeco(t), t)
        for t in ("aumenta o preço", "troca a foto da camisa por outra", "usa a cor da referência que mandei", "melhora o contraste do título", "coloca o logo mais em cima",
                  "refaça o botão maior", "muda o texto para Boas festas", "o preço ficou pequeno"):
            self.assertFalse(pesquisa.e_recomeco(t), t)

    def test_refazer_do_zero_marca_o_ajuste(self):
        from haizen import servicos
        t = {"id": 3, "pedido": "p", "arquivo": "", "agente": "criativos", "executor": "claude", "cliente_id": 1}
        with patch.object(servicos.store, "trabalho", return_value=t), patch.object(servicos, "_com_material", side_effect=lambda p, a: (p, [])), \
                patch.object(servicos.store, "criar_trabalho", return_value={"id": 4}), patch.object(servicos.store, "atualizar", side_effect=lambda i, **k: {"id": i, **k}), \
                patch.object(servicos, "_aprender"):
            n = servicos.refazer(3, "", recriar=True)
        self.assertTrue(pesquisa.e_recomeco(n["ajuste"]))
        self.assertEqual(n["revisao_de"], 3)

    def test_banco_de_fotos_nao_e_referencia(self):
        for b in ("minimal beige wall shadow", "red wall window light", "concrete texture", "studio backdrop", "parede com sombra"):
            self.assertIn("NÃO BUSQUEI", foco.foto_permitida(b, self.p), b)
        for b in ("christmas tree lights gifts", "open suitcase clothes", "beach brazil aerial"):
            self.assertEqual(foco.foto_permitida(b, self.p), "", b)
        self.assertIn("3 buscas", foco.foto_permitida("christmas gifts", self.p))

    def test_letra_miuda(self):
        self.assertTrue(any("miúda" in a for a in ferramentas.avisos_de_composicao({"miudos": ["frete (14px)", "10x (13px)"]})))
        self.assertFalse(any("miúda" in a for a in ferramentas.avisos_de_composicao({"miudos": ["rodapé (18px)"]})))


if __name__ == "__main__":
    unittest.main()

"""Repertório: referências do dono, receita das peças e novidade obrigatória."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image


class RepertorioTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.p = Path(self.dir.name)
        self.env = patch.dict(os.environ, {"JARVIS_DATA_DIR": self.dir.name, "HAIZEN_DB": str(self.p / "h.db")})
        self.env.start()
        self.dd = patch("core.data_paths.data_dir", return_value=self.dir.name)
        self.dd.start()
        from haizen import repertorio, store
        self.banco = patch.object(store, "caminho_banco", return_value=self.p / "h.db")
        self.banco.start()
        self.r, self.s = repertorio, store
        self.cli = store.salvar_cliente("Pousada Sol")["id"]
        self.outro = store.salvar_cliente("Clínica Lua")["id"]

    def tearDown(self):
        for x in (self.banco, self.dd, self.env):
            x.stop()
        self.dir.cleanup()

    def _img(self, nome="a.jpg", tam=(600, 800)):
        f = self.p / nome
        Image.new("RGB", tam, (20, 120, 90)).save(f)
        return f

    def _ref(self, cliente=None, tipo="post", nota=""):
        rid = self.r._criar(cliente, tipo, "Ref", "", nota)
        return self.r._mudar(rid, arquivos=self.r._copiar_imagens(rid, [self._img()]))["id"]

    def _t(self, i, **k):
        return {"id": i, "agente": "criativos", "cliente_id": self.cli, "pedido": "post novo", "titulo": f"Peça {i}", **k}

    def _entrega(self, t, assinatura):
        pasta = self.p / f"t{t['id']}"
        (pasta / "fontes").mkdir(parents=True, exist_ok=True)
        (pasta / "fontes" / "direcao.md").write_text(f"Linguagem: produzida\nAssinatura: {assinatura}\n", encoding="utf-8")
        return pasta

    A = "composição=herói central com arco; título=condensado gigante em cima; fundo=foto de praia; recurso=selo de preço; cor=amarelo"

    def test_referencias_do_cliente_entram_e_revezam(self):
        a, b = self._ref(self.cli, nota="o recorte saindo da moldura"), self._ref(self.cli)
        self._ref(self.outro)
        c, d = self._ref(), self._ref()
        txt = self.r.preparar(self._t(1), self.p / "w1")
        self.assertIn("o recorte saindo da moldura", txt)
        self.assertTrue((self.p / "w1/fontes/referencias/prancha-do-dono.jpg").is_file())
        usos = {x["id"]: x["usos"] for x in self.r.listar()}
        self.assertEqual((usos[a], usos[b], usos[c] + usos[d]), (1, 1, 1))
        self.r.preparar(self._t(2), self.p / "w2")
        usos = {x["id"]: x["usos"] for x in self.r.listar()}
        self.assertEqual((usos[c], usos[d]), (1, 1))                   # a que tinha ficado de fora entrou
        self.assertEqual(sum(usos.values()), 6)
        self.r.preparar(self._t(2), self.p / "w2")                      # continuar o mesmo trabalho não conta de novo
        self.assertEqual(sum(x["usos"] for x in self.r.listar()), 6)

    def test_nao_leva_referencia_de_outro_cliente(self):
        rid = self._ref(self.outro, nota="segredo da clínica")
        self.assertNotIn("segredo", self.r.preparar(self._t(1), self.p / "w"))
        self.assertNotIn("segredo", self.r.preparar(self._t(2, cliente_id=None), self.p / "w2"))
        self.assertEqual(self.r.obter(rid)["usos"], 0)

    def test_repetir_a_receita_reprova(self):
        t1, t2 = self._t(1), self._t(2)
        self.r.registrar(t1, self._entrega(t1, self.A))
        igual = self._entrega(t2, self.A.replace("amarelo", "coral").replace("foto de praia", "foto da praia"))
        self.assertIn("repete a receita", self.r.problemas_de_novidade(t2, igual)[0])
        nova = self._entrega(t2, "composição=vista de cima em grade; título=manuscrito pequeno no canto; fundo=papel kraft; "
                                 "recurso=carimbo de passaporte; cor=amarelo")
        self.assertEqual(self.r.problemas_de_novidade(t2, nova), [])

    def test_continuidade_serie_e_revisao_podem_repetir(self):
        t1 = self._t(1, projeto_id=7)
        self.r.registrar(t1, self._entrega(t1, self.A))
        for t in (self._t(2, projeto_id=7), self._t(3, pedido="no mesmo padrão do anterior"), self._t(4, revisao_de=1)):
            self.assertEqual(self.r.problemas_de_novidade(t, self._entrega(t, self.A)), [], t)
        self.assertTrue(self.r.problemas_de_novidade(self._t(5, projeto_id=8), self._entrega(self._t(5), self.A)))

    def test_sem_assinatura_e_apontado(self):
        t = self._t(1)
        pasta = self._entrega(t, "")
        self.assertIn("falta a linha", self.r.problemas_de_novidade(t, pasta)[0])

    def test_desafio_nao_repete_ate_acabar_a_lista(self):
        vistos = []
        for i in range(len(self.r.DESAFIOS["identidade"])):
            self.r.preparar(self._t(i + 1, agente="designer"), self.p / f"d{i}")
        vistos = [h["desafio"] for h in self._todas()]
        self.assertEqual(len(set(vistos)), len(self.r.DESAFIOS["identidade"]))
        self.assertNotIn("SUGESTÃO PARA VARIAR", self.r.preparar(self._t(99), self.p / "post"))     # em anúncio manda a referência

    def _todas(self):
        with self.s.conexao() as con:
            return [dict(x) for x in con.execute("SELECT * FROM assinaturas")]

    def test_link_interno_e_recusado(self):
        for ruim in ("http://127.0.0.1:8765/api", "http://localhost/x", "file:///etc/passwd", "http://10.0.0.5/", "http://169.254.169.254/",
                     "http://user:x@site.com/"):
            with self.assertRaises(ValueError, msg=ruim):
                self.r.adicionar_link(ruim, esperar=True)

    def test_link_guarda_as_pecas_na_ordem_ou_explica(self):
        img = self._img("p.jpg")

        def visual(cmd, *a, **k):
            return "OK x\nhttps://m.com/1.jpg\n" if cmd == "ver-site" else f"OK {img}\nFALHOU y\n"
        with patch.object(self.r, "_visual", side_effect=visual):
            r = self.r.adicionar_link("behance.net/gallery/1", self.cli, nota="selo", esperar=True)
        self.assertEqual((r["status"], len(r["arquivos"]), r["link"]), ("pronta", 1, "https://behance.net/gallery/1"))
        with patch.object(self.r, "_visual", return_value="OK x\n"):
            r = self.r.adicionar_link("https://instagram.com/p/1", esperar=True)
        self.assertEqual(r["status"], "erro")
        self.assertIn("prints", r["erro"])

    def test_busca_e_guardar_escolhidas(self):
        def visual(cmd, *a, **k):
            if cmd == "referencias":
                pasta = Path(a[a.index("--pasta") + 1])
                (pasta / "referencias-x.json").write_text(json.dumps({
                    "pinterest": [{"arquivo": str(self._img("p1.jpg")), "titulo": "Praia", "link": "https://pin/1"}],
                    "imagens": {"behance": ["https://b/1"]}, "capturas": [{"fonte": "behance", "url": "https://b"}],
                    "falhas": {"dribbble": "bloqueado"}}), encoding="utf-8")
                return ""
            return f"OK {self._img('b1.jpg')}\n"
        with patch.object(self.r, "_visual", side_effect=visual):
            b = self.r.buscar("pousada praia", esperar=True)
        self.assertEqual([x["fonte"] for x in b["itens"]], ["pinterest", "behance"])
        self.assertEqual(b["falhas"], ["dribbble"])
        r = self.r.guardar_da_busca(b["id"], [1, 0, 1, 99], self.cli, "post", "luz quente")
        self.assertEqual((len(r["arquivos"]), r["nota"], r["titulo"]), (2, "luz quente", "pousada praia"))
        with self.assertRaises(ValueError):
            self.r.guardar_da_busca("velha", [0])

    def test_busca_traz_pins_novos_primeiro(self):
        from haizen.producao import visual
        pins = [{"url": f"u{i}"} for i in range(10)]
        a = [p["url"] for p in visual._novos_primeiro(pins, 4)]
        b = [p["url"] for p in visual._novos_primeiro(pins, 4)]
        self.assertEqual((a, b), (["u0", "u1", "u2", "u3"], ["u4", "u5", "u6", "u7"]))

    def test_checagem_reprova_repeticao_mesmo_com_nota_alta(self):
        from haizen import executor
        t1, t2 = self._t(1), self._t(2)
        self.r.registrar(t1, self._entrega(t1, self.A))
        pasta = self._entrega(t2, self.A)
        with patch("haizen.executor.rodar_claude", return_value={"result": '{"nota": 9, "problemas": []}'}):
            nota, ok, prob = executor._avaliar_pecas(t2, pasta, [self._img()], [])
        self.assertFalse(ok)
        self.assertIn("repete a receita", prob[0])


if __name__ == "__main__":
    unittest.main()

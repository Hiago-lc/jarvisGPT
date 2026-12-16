import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock


class _Banco(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"JARVIS_DATA_DIR": self.tmp.name})
        self.env.start()
        from haizen import store, memoria
        self.store, self.memoria = store, memoria
        memoria._importados.clear()
        self.cli = store.salvar_cliente("Stylle Turismo")["id"]

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()


class MemoriaTests(_Banco):
    def test_ajuste_vira_regra_e_repetido_reforca(self):
        m = self.memoria
        r = m.destilar(self.cli, "cortou a calça de novo", "ajuste pedido", "Banner", "designer",
                       perguntar=lambda p: '{"acao":"nova","tipo":"regra","regra":"Nunca cortar a peça de roupa no recorte."}')
        self.assertEqual(r["acao"], "nova")
        m.destilar(self.cli, "de novo a calça", "ajuste pedido", "Banner 2", "designer",
                   perguntar=lambda p: f'{{"acao":"reforcar","id":{r["id"]}}}')
        itens = m.listar(self.cli)
        self.assertEqual(len(itens), 1)
        self.assertEqual(itens[0]["vezes"], 2)
        self.assertIn("JÁ PEDIDO 2 VEZES", m.para_prompt(self.cli))

    def test_ignora_o_que_nao_vale_para_o_futuro_e_guarda_nota_sem_claude(self):
        m = self.memoria
        self.assertIsNone(m.destilar(self.cli, "ok, pode", "aprovado", "x", "y", perguntar=lambda p: '{"acao":"ignorar"}'))
        r = m.destilar(self.cli, "prefere voz feminina", "contado", "x", "y", perguntar=mock.Mock(side_effect=RuntimeError))
        self.assertEqual(r["acao"], "nota")

    def test_editar_apagar_e_duplicado(self):
        m = self.memoria
        a = m.adicionar(self.cli, "Logo sempre no canto inferior direito.")
        b = m.adicionar(self.cli, "logo sempre no canto inferior direito")      # mesma ideia: reforça
        self.assertEqual(a["id"], b["id"]); self.assertEqual(b["vezes"], 2)
        m.editar(a["id"], "Logo sempre no canto inferior esquerdo.", "estilo")
        self.assertEqual(m.listar(self.cli)[0]["tipo"], "estilo")
        m.apagar(a["id"])
        self.assertEqual(m.listar(self.cli), [])

    def test_agente_e_revisor_recebem_as_regras(self):
        from haizen import executor
        self.memoria.adicionar(self.cli, "Usar no máximo 6 blocos de texto por arte.")
        with tempfile.TemporaryDirectory() as d:
            txt = executor.instrucoes_da_pasta(Path(d), None, None, "designer", False, self.cli)
        self.assertIn("Memória do cliente Stylle Turismo", txt)
        self.assertIn("6 blocos", txt)
        self.assertEqual(self.memoria.regras_para_checagem(self.cli), ["Usar no máximo 6 blocos de texto por arte."])

    def test_revisao_aprende_em_segundo_plano(self):
        from haizen import servicos
        t = self.store.criar_trabalho("designer", "Banner", "claude", self.cli, titulo="Banner")
        self.store.atualizar(t["id"], status="aguardando_aprovacao")
        with mock.patch.object(self.memoria, "_perguntar_claude",
                               return_value='{"acao":"nova","tipo":"regra","regra":"Nunca usar fundo branco."}'):
            servicos.refazer(t["id"], "tira esse fundo branco")
            for _ in range(50):
                if self.memoria.listar(self.cli):
                    break
                time.sleep(0.05)
        self.assertEqual(self.memoria.listar(self.cli)[0]["texto"], "Nunca usar fundo branco.")


class EconomiaTests(_Banco):
    def _lim(self, sessao=10, semana=20, previsao=50, passado=0.5):
        agora = time.time()
        return {"ok": True, "atualizado_em": agora,
                "sessao": {"pct": sessao, "reinicia_em": agora + 3600, "passado": 0.5, "previsao": sessao * 2},
                "semana": {"pct": semana, "reinicia_em": agora + 86400, "passado": passado, "previsao": previsao}}

    def test_decisoes(self):
        from haizen import economia
        cfg = {"ativa": True, "pesados": ["video", "dev"]}
        self.assertEqual(economia.decisao(self._lim(), cfg)["modo"], "normal")
        self.assertEqual(economia.decisao(self._lim(sessao=93), cfg)["modo"], "so_urgentes")
        self.assertEqual(economia.decisao(self._lim(semana=96), cfg)["modo"], "so_urgentes")
        d = economia.decisao(self._lim(semana=70, previsao=140), cfg)
        self.assertEqual((d["modo"], d["segurar"]), ("leve", ["video", "dev"]))
        self.assertEqual(economia.decisao(self._lim(sessao=99), {"ativa": False})["modo"], "normal")
        self.assertEqual(economia.decisao({"ok": False, "erro": "sem login"}, cfg)["modo"], "normal")

    def test_fila_segura_pesados_e_urgente_passa(self):
        s = self.store
        v = s.criar_trabalho("video", "reels", "claude", self.cli)
        d = s.criar_trabalho("designer", "post", "claude", self.cli)
        self.assertEqual(s.pegar_proximo(("video", "dev"))["id"], d["id"])        # vídeo segurado, post passa
        self.assertIsNone(s.pegar_proximo(("video", "dev")))
        self.assertIsNone(s.pegar_proximo(so_urgentes=True))
        s.atualizar(v["id"], urgente=1)
        self.assertEqual(s.pegar_proximo(so_urgentes=True)["id"], v["id"])

    def test_urgente_vai_na_frente(self):
        s = self.store
        a = s.criar_trabalho("designer", "a", "claude", self.cli)
        b = s.criar_trabalho("designer", "b", "claude", self.cli)
        s.atualizar(b["id"], urgente=1)
        self.assertEqual(s.pegar_proximo()["id"], b["id"])
        self.assertEqual(s.pegar_proximo()["id"], a["id"])


if __name__ == "__main__":
    unittest.main()


class DuasOpcoesTests(_Banco):
    def test_pedido_com_duas_opcoes_e_continuacao(self):
        from haizen import executor, servicos
        from unittest import mock as m
        with m.patch.object(servicos.agentes, "carregar", return_value=m.Mock(nome="designer", executor="claude", extras={})), \
                m.patch.object(servicos, "_quem", return_value=("claude", "")):
            r = servicos.delegar("designer", "banner de lançamento", "Stylle Turismo", duas_opcoes=True, urgente=True)
        t = r["trabalho"]
        self.assertEqual((t["opcoes"], t["urgente"]), (1, 1))
        self.assertIn("opcoes/opcao-A.png", executor.INSTRUCAO_OPCOES)
        self.assertTrue(executor.pergunta_do_agente(f"PERGUNTA: {executor.MARCA_OPCOES}. A) x. B) y. Qual?"))

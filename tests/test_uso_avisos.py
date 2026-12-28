"""Uso do Claude anotado em cada chamada, modelos por área e avisos."""
import json
import os
import time
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


class UsoTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        base = Path(self.dir.name)
        self.env = patch.dict(os.environ, {"JARVIS_DATA_DIR": str(base / "d"), "HAIZEN_DB": str(base / "h.db"),
                                           "HAIZEN_NOTIFICAR_WINDOWS": "0"})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.dir.cleanup()

    def _rodar(self, saida, codigo=0, **kw):
        from haizen import executor
        cp = subprocess.CompletedProcess([], codigo, saida, "")
        with patch.object(executor, "claude_disponivel", return_value="claude"), \
                patch("haizen.executor._processo", return_value=cp) as run:
            r = executor.rodar_claude(["-p"], "x", Path(self.dir.name) / "w", 10, **kw)
        return r, run

    def test_cada_chamada_fica_anotada(self):
        from haizen import uso
        saida = json.dumps({"result": "ok", "session_id": "s", "total_cost_usd": 0.42, "duration_ms": 61000,
                            "num_turns": 7, "usage": {"input_tokens": 10, "output_tokens": 900,
                                                      "cache_creation_input_tokens": 5000, "cache_read_input_tokens": 80000},
                            "modelUsage": {"claude-opus-5-5": {}}})
        r, _ = self._rodar(saida, origem="agente", referencia="12 Criativos")
        self.assertEqual(r["session_id"], "s")
        res = uso.resumo(7)
        self.assertEqual(res["hoje"]["chamadas"], 1)
        self.assertAlmostEqual(res["hoje"]["custo_usd"], 0.42)
        self.assertEqual(res["recentes"][0]["modelo"], "opus-5-5")
        self.assertEqual(res["maiores"][0]["referencia"], "12 Criativos")
        self.assertIn("agente", res["por_origem"])

    def test_limite_atingido_vira_aviso(self):
        from haizen import notificar, uso
        saida = json.dumps({"is_error": True, "result": "Claude AI usage limit reached|1793900000"})
        with self.assertRaises(RuntimeError):
            self._rodar(saida, codigo=1)
        self.assertIsNotNone(uso.resumo(1)["limite"])
        self.assertEqual(notificar.listar()[0]["titulo"], "Limite do Claude")

    def test_modelos_por_area(self):
        from haizen import uso
        self.assertEqual(uso.modelo("jarvis"), "sonnet")
        self.assertEqual(uso.modelo("agentes", "opus"), "opus")          # o do agente vale no padrão
        uso.salvar_config({"modelos": {"agentes": "sonnet", "jarvis": "invalido"}})
        self.assertEqual(uso.modelo("agentes", "opus"), "sonnet")
        self.assertEqual(uso.modelo("jarvis"), "sonnet")

    def test_producao_usa_o_modelo_e_retoma_a_sessao(self):
        from haizen import executor
        saida = json.dumps({"result": "feito", "session_id": "s2"})
        from haizen import executor as ex
        cp = subprocess.CompletedProcess([], 0, saida, "")
        with patch.object(ex, "claude_disponivel", return_value="claude"), \
                patch("haizen.executor._processo", return_value=cp) as run:
            executor.executar_producao("p", Path(self.dir.name) / "w", [], modelo="opus", sessao="s1")
        cmd = run.call_args[0][0]
        self.assertEqual(cmd[cmd.index("--model") + 1], "opus")
        self.assertEqual(cmd[cmd.index("--resume") + 1], "s1")

    def test_avisos_em_ordem(self):
        from haizen import notificar
        a = notificar.avisar("Pronto para aprovar", "Criativos", "aprovacao", "#/agentes/3")
        notificar.avisar("Pergunta", "Qual o preço?", "pergunta")
        self.assertEqual(notificar.ultimo_id(), a["id"] + 1)
        self.assertEqual([x["titulo"] for x in notificar.listar(a["id"])], ["Pergunta"])


if __name__ == "__main__":
    unittest.main()


class ProducaoMcpTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.pasta = Path(self.dir.name) / "trabalho"
        self.pasta.mkdir()
        self.env = patch.dict(os.environ, {"HAIZEN_TRABALHO_PASTA": str(self.pasta)})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.dir.cleanup()

    def test_so_grava_dentro_da_pasta_do_trabalho(self):
        from haizen.producao import mcp_producao as m
        self.assertEqual(m._dentro("saida.mp4"), (self.pasta / "saida.mp4").resolve())
        with self.assertRaises(ValueError):
            m._dentro(str(Path(self.dir.name) / "fora.mp4"))
        with self.assertRaises(ValueError):
            m._dentro("../fora.png")
        self.assertEqual(m._dentro(str(Path(self.dir.name) / "cliente.png"), gravar=False).name, "cliente.png")

    def test_producao_liga_o_servidor_de_ferramentas(self):
        from haizen import executor
        cp = subprocess.CompletedProcess([], 0, json.dumps({"result": "ok", "session_id": "s"}), "")
        with patch.object(executor, "claude_disponivel", return_value="claude"), \
                patch("haizen.executor._processo", return_value=cp) as run:
            executor.executar_producao("p", self.pasta, [])
        cmd = run.call_args[0][0]
        cfg = json.loads(Path(cmd[cmd.index("--mcp-config") + 1]).read_text(encoding="utf-8"))
        self.assertEqual(cfg["mcpServers"]["producao"]["env"]["HAIZEN_TRABALHO_PASTA"], str(self.pasta))
        permitidas = cmd[cmd.index("--allowedTools") + 1].split(",")
        self.assertIn("mcp__producao", permitidas)
        self.assertIn("PowerShell(python:*)", permitidas)
        self.assertEqual(executor.arquivos_da_pasta(str(self.pasta)), [])        # a config não aparece como entrega


class RevisaoGeralTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.dir = tempfile.TemporaryDirectory()
        b = Path(self.dir.name)
        self.env = patch.dict(os.environ, {"JARVIS_DATA_DIR": str(b / "d"), "HAIZEN_DB": str(b / "h.db"),
                                           "HAIZEN_NOTIFICAR_WINDOWS": "0", "JARVIS_CEREBRO": "local"})
        self.env.start()
        (b / "d").mkdir()

    def tearDown(self):
        self.env.stop()
        self.dir.cleanup()

    def test_custo_de_sessao_retomada_conta_so_a_diferenca(self):
        from haizen import uso
        uso.registrar({"session_id": "S", "total_cost_usd": 1.0}, "jarvis")
        uso.salvar_config({"modelos": {"jarvis": "sonnet"}})          # não apaga as sessões
        uso.registrar({"session_id": "S", "total_cost_usd": 1.3}, "jarvis")
        self.assertAlmostEqual(uso.resumo()["hoje"]["custo_usd"], 1.3)

    def test_horario_de_volta_do_limite(self):
        import datetime as dt
        from haizen import uso
        agora = dt.datetime(2026, 11, 5, 10, 0).timestamp()
        v = dt.datetime.fromtimestamp(uso.volta_em("You've hit your session limit · resets 2:20pm (America/Sao_Paulo)", agora))
        self.assertEqual((v.hour, v.minute), (14, 22))
        self.assertTrue(uso.e_limite("You've hit your session limit · resets 2:20pm"))
        self.assertEqual(uso.volta_em("sem horário", agora), agora + 3600)

    def test_conversa_do_jarvis_recomeca_quando_cresce_ou_vira_o_dia(self):
        import time
        from haizen.central import claude_cerebro as cc
        cc._guardar_sessao("A", 1000)
        self.assertEqual(cc.sessao(), "A")
        cc._guardar_sessao("A", cc.LIMITE_CONTEXTO + 1)
        self.assertEqual(cc.sessao(), "")
        cc._arquivo_sessao().write_text(json.dumps({"id": "B", "inicio": time.time() - 2 * 86400}), encoding="utf-8")
        self.assertEqual(cc.sessao(), "")

    def test_cancelar_tira_da_fila_e_tentar_de_novo_volta(self):
        from haizen import servicos, store
        t = store.criar_trabalho("criativos", "peça", "claude")
        servicos.cancelar(t["id"])
        c = store.trabalho(t["id"])
        self.assertEqual(c["status"], "erro")
        self.assertIn("Cancelado", c["erro"])
        self.assertIsNone(store.pegar_proximo())
        servicos.tentar_de_novo(t["id"])
        self.assertEqual(store.trabalho(t["id"])["status"], "na_fila")

    def test_cancelado_no_meio_marca_e_segue_a_fila(self):
        from haizen import executor, store, worker
        a = store.criar_trabalho("criativos", "peça A", "claude")
        b = store.criar_trabalho("criativos", "peça B", "claude")
        feitos = []

        def executar(t):
            if t["id"] == a["id"]:
                raise executor.Cancelado("cancelado por você")
            feitos.append(t["id"])
            raise RuntimeError("falhou")
        with patch("haizen.executor.executar", side_effect=executar):
            worker._rodar()
        self.assertIn("Cancelado", store.trabalho(a["id"])["erro"])
        self.assertEqual(feitos, [b["id"]])

    def test_trabalho_apagado_no_meio_nao_derruba_a_fila(self):
        from haizen import store, worker
        a = store.criar_trabalho("criativos", "peça A", "claude")
        b = store.criar_trabalho("criativos", "peça B", "claude")
        if a is None:
            self.skipTest("sem criar_trabalho")
        feitos = []

        def executar(t):
            if t["id"] == a["id"]:
                store.apagar_trabalho(a["id"])
                raise KeyError(f"não existe o trabalho {a['id']}")
            feitos.append(t["id"])
            raise RuntimeError("falhou de verdade")
        with patch("haizen.executor.executar", side_effect=executar):
            worker._rodar()                      # não pode levantar
        self.assertEqual(feitos, [b["id"]])
        self.assertEqual(store.trabalho(b["id"])["status"], "erro")

    def test_limite_para_a_fila_e_ela_volta_sozinha(self):
        from haizen import store, worker
        t = store.criar_trabalho("criativos", "peça", "claude")
        if t is None:
            self.skipTest("sem criar_trabalho")
        with patch("haizen.executor.executar", side_effect=RuntimeError("You've hit your session limit · resets 2:20pm")), \
                patch("haizen.worker.agendar_retomada") as ag:
            worker._rodar()
        self.assertTrue(store.trabalho(t["id"])["erro"].startswith(worker.LIMITE_MARCA))
        ag.assert_called_once()
        with patch("haizen.worker.iniciar"), patch("haizen.executor.claude_disponivel", return_value="claude"):
            self.assertEqual(worker.retomar_apos_limite(), 1)
        self.assertEqual(store.trabalho(t["id"])["status"], "na_fila")


class LoginCaiuTests(unittest.TestCase):
    """Sem login, a fila espera (não queima um trabalho por vez) e volta sozinha quando a pessoa conecta."""
    def setUp(self):
        import tempfile
        from haizen import store, worker
        self.dir = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"JARVIS_DATA_DIR": self.dir.name, "HAIZEN_DB": os.path.join(self.dir.name, "h.db"),
                                           "CLAUDE_CONFIG_DIR": self.dir.name, "HAIZEN_NOTIFICAR_WINDOWS": "0"})
        self.env.start()
        self.w, self.store = worker, store
        self.a, self.b = (store.criar_trabalho("criativos", p, "claude")["id"] for p in ("um", "dois"))

    def tearDown(self):
        if self.w._login["timer"] is not None:
            self.w._login["timer"].cancel()
        self.w._login.update(timer=None, desde=0.0, arquivo=0.0, prova=0.0)
        self.env.stop()
        self.dir.cleanup()

    def test_espera_e_volta_sozinha(self):
        from haizen import executor
        with patch("haizen.executor.executar", side_effect=RuntimeError(executor.AVISO_LOGIN)) as ex, patch("haizen.worker._notificar"):
            self.w._rodar()
        self.assertEqual(ex.call_count, 1)
        self.assertEqual([self.store.trabalho(i)["status"] for i in (self.a, self.b)], ["erro", "na_fila"])
        self.assertIn("não está conectado", self.w.motivo_parado(self.store.trabalho(self.b))["texto"])
        self.assertFalse(self.w.iniciar())
        with patch("haizen.worker._claude_responde") as fala, patch("haizen.worker.iniciar"):
            self.w._conferir_login()
            fala.assert_not_called()                              # nada mudou: nem pergunta
            with open(os.path.join(self.dir.name, ".credentials.json"), "w") as f:
                f.write("{}")
            fala.return_value = False
            self.w._conferir_login()
            self.assertTrue(self.w.sem_login())
            os.utime(os.path.join(self.dir.name, ".credentials.json"), (1, 1))
            fala.return_value = True
            self.w._conferir_login()
        self.assertFalse(self.w.sem_login())
        self.assertEqual(self.store.trabalho(self.a)["status"], "na_fila")

    def test_urgente_tenta_ja_mesmo_esperando_e_explica_quando_nao_da(self):
        import time
        with patch("haizen.worker.iniciar") as ini, patch("haizen.uso.limpar_limite"):
            self.w._login["desde"] = time.time()
            t, aviso = self.w.marcar_urgente(self.b)
            self.assertIn("começando agora", aviso)
            self.assertFalse(self.w.sem_login())
            self.assertTrue(ini.called)
            self.store.atualizar(self.a, status="erro", erro=self.w.LIMITE_MARCA + " x")
            self.assertEqual(self.w.marcar_urgente(self.a)[0]["status"], "na_fila")     # parado pelo limite também volta
            with patch("haizen.executor.em_execucao", return_value=self.a):
                self.assertIn("É o próximo", self.w.marcar_urgente(self.b)[1])
            with patch("haizen.worker.pausado_manual", return_value=True):
                self.assertIn("pausada", self.w.marcar_urgente(self.b)[1])
        self.assertEqual(self.store.pegar_proximo()["id"], self.a)

    def test_sys_exit_de_uma_ferramenta_nao_mata_a_fila(self):
        with patch("haizen.executor.executar", side_effect=SystemExit("ERRO: nenhuma imagem")) as ex, patch("haizen.worker._notificar"):
            self.w._rodar()
        self.assertEqual(ex.call_count, 2)                        # o segundo também foi tentado
        self.assertEqual([self.store.trabalho(i)["status"] for i in (self.a, self.b)], ["erro", "erro"])

    def test_leitura_presa_no_drive_nao_segura_o_trabalho(self):
        import time
        from haizen import executor
        with self.assertRaises(TimeoutError):
            executor._com_prazo("teste", .1, time.sleep, 5)
        self.assertEqual(executor._com_prazo("teste", 5, lambda x: x + 1, 1), 2)

    def test_os_que_falharam_na_versao_antiga_tambem_voltam(self):
        self.store.atualizar(self.a, status="erro", erro="RuntimeError: O Claude Code deste PC não está conectado à sua conta. Para conectar: ...")
        self.store.atualizar(self.b, status="erro", erro="ValueError: outra coisa")
        with patch("haizen.worker.iniciar"):
            self.assertEqual(self.w.retomar_apos_limite(), 1)
        self.assertEqual([self.store.trabalho(i)["status"] for i in (self.a, self.b)], ["na_fila", "erro"])


class LimiteLiberadoAntesTests(unittest.TestCase):
    """O dono reinicia o limite antes do horário: a fila tem que perceber."""
    def setUp(self):
        import tempfile
        from haizen import store, worker
        self.dir = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"JARVIS_DATA_DIR": self.dir.name, "HAIZEN_DB": os.path.join(self.dir.name, "h.db")})
        self.env.start()
        self.w, self.store = worker, store
        t = store.criar_trabalho("criativos", "peça", "claude")
        self.tid = t["id"]
        store.atualizar(self.tid, status="erro", erro=worker.LIMITE_MARCA + " volta sozinho às 19:00.")
        worker._vigia.update(cedo=0.0)
        worker.agendar_retomada(time.time() + 7200)
        self.ini = patch("haizen.worker.iniciar")
        self.ini.start()

    def tearDown(self):
        for d in (self.w._retomada, self.w._vigia):
            if d["timer"] is not None:
                d["timer"].cancel()
        self.w._retomada.update(timer=None, em=0.0)
        self.w._vigia.update(timer=None, cedo=0.0)
        self.ini.stop()
        self.env.stop()
        self.dir.cleanup()

    def _numeros(self, sessao, semana=40, **extra):
        return patch("haizen.assinatura.limites", return_value={"ok": True, "sessao": {"pct": sessao}, "semana": {"pct": semana}, **extra})

    def test_percebe_sozinho_e_retoma(self):
        for caso in (dict(sessao=100), dict(sessao=2, semana=100), dict(sessao=2, velho=True)):
            with self._numeros(**caso):
                self.w._conferir_limite()
            self.assertTrue(self.w.pausado_ate(), caso)
        with self._numeros(3):
            self.w._conferir_limite()
        self.assertFalse(self.w.pausado_ate())
        self.assertEqual(self.store.trabalho(self.tid)["status"], "na_fila")

    def test_tela_explica_e_continuar_agora_fura_a_espera(self):
        self.store.atualizar(self.tid, status="na_fila", erro="")
        self.assertIn("Esperando o limite do Claude", self.w.motivo_parado(self.store.trabalho(self.tid))["texto"])
        t = self.w.rodar_agora(self.tid)
        self.assertEqual((t["status"], bool(t["urgente"]), self.w.pausado_ate()), ("na_fila", True, 0.0))
        self.store.atualizar(self.tid, status="aprovado")
        self.assertIsNone(self.w.motivo_parado(self.store.trabalho(self.tid)))
        with self.assertRaises(ValueError):
            self.w.rodar_agora(self.tid)

    def test_sem_os_numeros_pergunta_ao_claude(self):
        self.w._vigia.pop("prova", None)
        with self._numeros(100, velho=True), patch("haizen.executor.rodar_claude", return_value={"result": "ok"}):
            self.w._conferir_limite()
        self.assertFalse(self.w.pausado_ate())

    def test_horario_no_fuso_da_mensagem(self):
        import calendar
        from haizen import uso
        agora = calendar.timegm((2026, 12, 22, 19, 10, 0))          # 16:10 em São Paulo
        self.assertEqual(uso.volta_em("resets 5:20pm (America/Sao_Paulo)", agora) - agora, 70 * 60 + 120)

    def test_nao_fica_batendo_no_limite(self):
        self.w._vigia["cedo"] = time.time() - 60
        with self._numeros(3):
            self.w._conferir_limite()
        self.assertTrue(self.w.pausado_ate())

    def test_botao_retoma_na_hora_e_vale_depois_de_reiniciar(self):
        from haizen import uso
        uso.marcar_limite("You've hit your session limit · resets 7pm")
        self.assertIn("limite", uso.config())
        self.w.retomar()
        self.assertFalse(self.w.pausado_ate())
        self.assertFalse(uso.config().get("limite"))
        self.assertEqual(self.store.trabalho(self.tid)["status"], "na_fila")


class ContinuacaoTests(unittest.TestCase):
    """Trabalho longo que passa do tempo continua a mesma conversa, sem começar do zero."""
    def setUp(self):
        import tempfile
        self.dir = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"JARVIS_DATA_DIR": self.dir.name})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.dir.cleanup()

    def test_tempo_esgotado_guarda_a_conversa_e_continua(self):
        from haizen import executor, store
        t = store.criar_trabalho("video", "faz o vídeo", "claude", None)
        chamadas = []

        def falso(prompt, pasta, leitura, **kw):
            chamadas.append(kw)
            if len(chamadas) == 1:
                raise executor.TempoEsgotado("passou")
            return {"result": "pronto", "session_id": kw.get("sessao")}
        with patch.object(executor, "executar_producao", side_effect=falso):
            with self.assertRaises(executor.TempoEsgotado):
                executor._producao_continuavel(store.trabalho(t["id"]), "p", Path(self.dir.name), [], "", "r", "")
            sid = store.trabalho(t["id"])["retomar"]
            self.assertEqual(chamadas[0]["nova_sessao"], sid)
            store.atualizar(t["id"], interrupcoes=1)
            r = executor._producao_continuavel(store.trabalho(t["id"]), "p", Path(self.dir.name), [], "", "r", "")
        self.assertEqual(chamadas[1]["sessao"], sid)
        self.assertEqual(r["result"], "pronto")
        self.assertEqual(store.trabalho(t["id"])["retomar"], "")


class RevisaoTests(unittest.TestCase):
    """Refazer com ajuste: parte da versão anterior e muda só o que foi pedido."""
    def setUp(self):
        import tempfile
        self.dir = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"JARVIS_DATA_DIR": self.dir.name, "HAIZEN_QA": "0"})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.dir.cleanup()

    def test_nova_versao_copia_a_anterior_e_pede_so_o_ajuste(self):
        from haizen import executor, servicos, store
        ant = Path(self.dir.name) / "entrega v1"
        (ant / "fontes").mkdir(parents=True)
        (ant / "post.png").write_bytes(b"png")
        (ant / "fontes" / "post.html").write_text("<h1>Black Friday</h1>")
        (ant / "RELATORIO.md").write_text("feito")
        t = store.criar_trabalho("designer", "post de black friday", "claude", None)
        store.atualizar(t["id"], status="aguardando_aprovacao", pasta=str(ant), arquivo=str(ant / "post.png"))
        novo = servicos.refazer(t["id"], "trocar o título para Cyber Monday")
        self.assertEqual(novo["revisao_de"], t["id"])
        self.assertEqual(novo["ajuste"], "trocar o título para Cyber Monday")
        nova_pasta = Path(self.dir.name) / "entrega v2"
        nova_pasta.mkdir()
        visto = {}

        def falso(tt, prompt, pasta, leitura, sessao, ref, modelo):
            visto.update(prompt=prompt, leitura=leitura, claude=(pasta / "CLAUDE.md").read_text())
            return {"result": "Trocado o título em post.png.", "session_id": "s"}
        with patch.object(executor, "pastas_do_trabalho", return_value=(nova_pasta, None, None)), \
                patch.object(executor, "_producao_continuavel", side_effect=falso), \
                patch.object(executor, "claude_sem_login", return_value=False):
            executor.executar(store.trabalho(novo["id"]))
        self.assertTrue((nova_pasta / "post.png").is_file())
        self.assertTrue((nova_pasta / "fontes" / "post.html").is_file())
        self.assertTrue((nova_pasta / "fontes" / "RELATORIO-versao-anterior.md").is_file())
        self.assertIn("ÚNICA mudança", visto["prompt"])
        self.assertIn("Cyber Monday", visto["prompt"])
        self.assertIn("MODO REVISÃO", visto["claude"])
        self.assertNotIn("Padrão de criação da HAIZEN", visto["claude"])
        self.assertIn(ant, visto["leitura"])

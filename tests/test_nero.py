import json
import os
import tempfile
import unittest
from unittest.mock import patch

from haizen import nero


def _fala(*partes):
    return {"candidates": [{"content": {"parts": list(partes)}}]}


class NeroTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"HAIZEN_DB": os.path.join(self.d.name, "h.db"), "JARVIS_DATA_DIR": self.d.name,
                                           "NERO_GEMINI_API_KEY": "chave-secreta", "GEMINI_API_KEY": ""})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.d.cleanup()

    def test_chamada_manda_token_curto_e_nunca_a_chave(self):
        with patch.object(nero, "_pedir", return_value={"name": "auth_tokens/t"}) as p:
            r = nero.chamada("financeiro", "", 0)
            simples = nero.chamada("financeiro", "h1", 2)
        self.assertNotIn("chave-secreta", json.dumps(r))
        self.assertTrue(r["url"].endswith("access_token=auth_tokens/t"))
        self.assertEqual(p.call_args_list[0].args[1]["uses"], 1)
        self.assertIn("Financeiro", r["setup"]["systemInstruction"]["parts"][0]["text"])
        self.assertIn("speechConfig", r["setup"]["generationConfig"])
        self.assertEqual((simples["setup"]["model"], simples["setup"]["sessionResumption"]), ("models/gemini-4-live", {"handle": "h1"}))
        self.assertNotIn("speechConfig", simples["setup"]["generationConfig"])
        modos = {f["name"]: f["behavior"] for f in r["setup"]["tools"][0]["functionDeclarations"]}
        self.assertEqual((modos["pedir_ao_atlas"], modos["consultar"]), ("NON_BLOCKING", "BLOCKING"))

    def test_agentes_nao_recebem_a_chave(self):
        from haizen import executor
        self.assertNotIn("chave-secreta", json.dumps([executor._ambiente_assinatura(), executor.env_mcp(executor.MCP_PRODUCAO, chaves=True)]))

    def test_sem_chave_o_chat_vai_para_o_atlas(self):
        with patch.dict(os.environ, {"NERO_GEMINI_API_KEY": ""}):
            self.assertEqual(nero.mensagem("oi")["encaminhar"], "oi")
            with self.assertRaises(ValueError):
                nero.chamada()

    def test_so_as_consultas_da_lista(self):
        for args in ({"o_que": "excluir_registro"}, {"o_que": "whatsapp_enviar"}, {"o_que": "listar", "tipo": "tarefas/1/acessos"}, "x"):
            self.assertIn("erro", nero.ferramenta("consultar", args), args)
        self.assertIn("erro", nero.ferramenta("trafego_aprovar", {}))

    def test_chat_consulta_le_a_tela_e_responde(self):
        respostas = iter([_fala({"functionCall": {"name": "ler_tela", "args": {}}, "thoughtSignature": "s"}, {"functionCall": {"name": "consultar", "args": {"o_que": "painel"}}}),
                          _fala({"functionCall": {"name": "abrir_tela", "args": {"tela": "clientes"}}}), _fala({"text": "R$ 10"})])
        corpos = []
        with patch.object(nero, "_gerar", side_effect=lambda c: (corpos.append(json.loads(json.dumps(c))), next(respostas))[1]), \
                patch("haizen.central.mcp_jarvis.painel", return_value={"recebido": 10}):
            r = nero.mensagem("e isso?", "financeiro", "Total 10")
        self.assertEqual((r["resposta"], r["abrir"], r["acoes"], r["encaminhar"]), ("R$ 10", "clientes", ["painel"], ""))
        self.assertEqual(corpos[1]["contents"][1]["parts"][0]["thoughtSignature"], "s")
        self.assertIn("Total 10", json.dumps(corpos[1]))
        from haizen.central import cerebro
        self.assertEqual([m["texto"] for m in cerebro.historico()], ["e isso?", "R$ 10"])

    def test_pedido_grande_e_encaminhado_e_falha_nao_duplica(self):
        with patch.object(nero, "_gerar", return_value=_fala({"functionCall": {"name": "pedir_ao_atlas", "args": {"pedido": "post de natal da Loja X"}}})):
            self.assertEqual(nero.mensagem("faz um post")["encaminhar"], "post de natal da Loja X")
        with patch.object(nero, "_gerar", side_effect=RuntimeError("503")):
            self.assertEqual(nero.mensagem("oi")["encaminhar"], "oi")
        seq = iter([_fala({"functionCall": {"name": "criar_tarefa", "args": {"titulo": "A"}}})])

        def gerar(_):
            try:
                return next(seq)
            except StopIteration:
                raise RuntimeError("503") from None
        with patch.object(nero, "_gerar", side_effect=gerar), patch("haizen.central.mcp_jarvis.registrar", return_value={"id": 1}):
            r = nero.mensagem("cria a tarefa A")
        self.assertEqual(r["encaminhar"], "")          # já criou: repetir pelo Atlas faria outra
        self.assertIn("Confira", r["resposta"])


if __name__ == "__main__":
    unittest.main()

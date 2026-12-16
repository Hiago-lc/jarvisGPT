import datetime as dt
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock


class RelatorioClienteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"JARVIS_DATA_DIR": self.tmp.name}); self.env.start()

    def tearDown(self):
        self.env.stop(); self.tmp.cleanup()

    def test_coleta_so_o_mes_e_o_cliente(self):
        from haizen import relatorio_cliente as R, store
        a = store.salvar_cliente("Stylle")["id"]; b = store.salvar_cliente("KHOTZ")["id"]
        nov = dt.datetime(2026, 11, 15).timestamp(); dez = dt.datetime(2026, 12, 2).timestamp()
        for cli, quando, tit in ((a, nov, "Carrossel"), (a, dez, "Reels"), (b, nov, "Banner")):
            t = store.criar_trabalho("criativos", tit, "claude", cli, titulo=tit)
            store.atualizar(t["id"], status="aprovado")
            with store.conexao() as con:
                con.execute("UPDATE trabalhos SET atualizado_em=? WHERE id=?", (quando, t["id"]))
        d = R.coletar(a, "2026-11")
        self.assertEqual([e["titulo"] for e in d["entregas"]], ["Carrossel"])
        self.assertIn("1 entrega", R.mensagem("Stylle", "2026-11", d))
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIn("Carrossel", R.html_relatorio("Stylle", "2026-11", d, Path(tmp)))

    def test_um_por_cliente_com_entrega(self):
        from haizen import relatorio_cliente as R, store
        a = store.salvar_cliente("Stylle")["id"]; store.salvar_cliente("Sem entrega")
        t = store.criar_trabalho("criativos", "x", "claude", a); store.atualizar(t["id"], status="aprovado")
        with store.conexao() as con:
            con.execute("UPDATE trabalhos SET atualizado_em=? WHERE id=?", (dt.datetime(2026, 11, 3).timestamp(), t["id"]))
        with mock.patch.object(R, "gerar") as g:
            self.assertEqual(R.gerar_do_mes("2026-11"), 1)
        g.assert_called_once_with(a, "2026-11")


if __name__ == "__main__":
    unittest.main()

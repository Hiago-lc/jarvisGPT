import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch


class CancelarTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.env = patch.dict(os.environ, {"JARVIS_DATA_DIR": self.d})
        self.env.start()
        from haizen import store
        store._conexao = None if hasattr(store, "_conexao") else None

    def tearDown(self):
        self.env.stop()

    def test_processo_e_parado_na_hora(self):
        from haizen import executor
        resultado = {}

        def rodar():
            with executor._TRAVA_EXEC:
                executor._EM_EXECUCAO["tid"] = 77
                executor._CANCELADOS.discard(77)
            try:
                executor._processo([sys.executable, "-c", "import time; time.sleep(60)"], input="", cwd=self.d,
                                   env=dict(os.environ), timeout=120)
                resultado["fim"] = "terminou"
            except executor.Cancelado:
                resultado["fim"] = "cancelado"
            finally:
                executor._EM_EXECUCAO["tid"] = None
        th = threading.Thread(target=rodar)
        inicio = time.time()
        th.start()
        for _ in range(100):
            if executor._EM_EXECUCAO["procs"]:
                break
            time.sleep(0.05)
        self.assertTrue(executor.cancelar(77))
        th.join(20)
        self.assertEqual(resultado.get("fim"), "cancelado")
        self.assertLess(time.time() - inicio, 15)
        self.assertFalse(executor.cancelar(77))          # já não está rodando

    def test_pausa_fica_gravada_e_segura_a_fila(self):
        from haizen import worker
        self.assertFalse(worker.pausado_manual())
        worker.pausar()
        self.assertTrue(worker.pausado_manual())
        self.assertTrue(Path(self.d, "fila_pausada").exists())
        with patch.object(worker.threading, "Thread") as th:
            self.assertFalse(worker.iniciar())
            th.assert_not_called()
        with patch.object(worker, "iniciar") as ini:
            worker.retomar()
            ini.assert_called_once()
        self.assertFalse(worker.pausado_manual())


if __name__ == "__main__":
    unittest.main()

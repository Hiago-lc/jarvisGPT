import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from haizen import executor


class EntregaNoClienteTests(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.raiz = self.d / "CLIENTES"
        (self.raiz / "00 - HAIZEN" / "JARVIS - para revisar" / "0042 - Escopo").mkdir(parents=True)
        (self.raiz / "79 - Match Jobs").mkdir()
        (self.raiz / "10 - KHOTZ" / "46 - Campanha Natal").mkdir(parents=True)
        self.trab = self.raiz / "00 - HAIZEN" / "JARVIS - para revisar" / "0042 - Escopo"
        (self.trab / "Escopo.pdf").write_bytes(b"%PDF")
        (self.trab / "RELATORIO.md").write_text("r")
        (self.trab / "fontes").mkdir()
        (self.trab / "fontes" / "escopo.html").write_text("h")
        self.p = patch.object(executor, "_raiz_clientes", return_value=self.raiz)
        self.p.start()

    def tearDown(self):
        self.p.stop()

    def _t(self, pedido):
        return {"id": 42, "agente": "documentos", "titulo": "Escopo do sistema", "pasta": str(self.trab), "pedido": pedido}

    def test_pasta_nova_citada_recebe_so_os_finais(self):
        d = executor.entregar_no_cliente(self._t("Monte o escopo e grave na pasta do cliente 79 - Match Jobs"))
        self.assertEqual(d, self.raiz / "79 - Match Jobs" / "01 - Escopo do sistema")
        self.assertEqual(sorted(f.name for f in d.iterdir()), ["Escopo.pdf"])

    def test_numera_depois_das_pastas_do_cliente_e_nao_sobrescreve(self):
        pedido = "salve na pasta da KHOTZ"
        d1 = executor.entregar_no_cliente(self._t(pedido))
        self.assertEqual(d1.name, "47 - Escopo do sistema")

    def test_sem_pedir_para_gravar_nao_copia(self):
        self.assertIsNone(executor.entregar_no_cliente(self._t("Monte o escopo do sistema da Match Jobs")))

    def test_pasta_citada_mesmo_sem_cadastro(self):
        self.assertEqual(executor.pasta_cliente_citada("grava em G:\\Meu Drive\\CLIENTES\\79 - Match Jobs\\"),
                         self.raiz / "79 - Match Jobs")
        self.assertEqual(executor.pasta_cliente_citada("para a match jobs"), self.raiz / "79 - Match Jobs")


if __name__ == "__main__":
    unittest.main()

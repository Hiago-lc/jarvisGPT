import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


class PastasClientesTests(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.env = patch.dict(os.environ, {"JARVIS_DATA_DIR": str(self.d / "dados")})
        self.env.start()
        self.raiz = self.d / "CLIENTES"
        for n in ("10 - KHOTZ", "78 - FCO Guita", "79 - Match Jobs"):
            (self.raiz / n).mkdir(parents=True)
        from haizen import store
        self.store = store
        with store.conexao() as con:
            con.execute("INSERT INTO marcas(nome, chave, pasta) VALUES(?,?,?)",
                        ("KHOTZ", "khotz", str(self.raiz / "10 - KHOTZ")))
        from haizen.central import servidor
        self.s = servidor
        self.p = patch.object(servidor, "_raiz_clientes", return_value=self.raiz)
        self.p.start()

    def tearDown(self):
        self.p.stop()
        self.env.stop()

    def test_lista_so_as_pastas_sem_cadastro(self):
        nomes = [p["nome"] for p in self.s._pastas_novas()["pastas"]]
        self.assertEqual(nomes, ["78 - FCO Guita", "79 - Match Jobs"])

    def test_liga_pasta_existente_ao_cliente(self):
        from haizen.central import dados
        cli = dados.criar("clientes", {"nome": "Match Jobs"})
        m = self.s._nova_pasta_de_cliente({"cliente_id": cli["id"], "pasta": str(self.raiz / "79 - Match Jobs")})
        self.assertEqual(m["nome"], "Match Jobs")
        self.assertEqual(self.store.pasta_da_marca(cli["id"]), str(self.raiz / "79 - Match Jobs"))
        self.assertNotIn("79 - Match Jobs", [p["nome"] for p in self.s._pastas_novas()["pastas"]])

    def test_cria_pasta_nova_com_proximo_numero(self):
        from haizen.central import dados
        cli = dados.criar("clientes", {"nome": "Padaria Sol"})
        m = self.s._nova_pasta_de_cliente({"cliente_id": cli["id"], "nome": "Padaria Sol"})
        self.assertTrue((self.raiz / "80 - Padaria Sol").is_dir())
        self.assertEqual(m["pasta"], str(self.raiz / "80 - Padaria Sol"))

    def test_pasta_fora_de_clientes_e_recusada(self):
        fora = self.d / "outra"
        fora.mkdir()
        with self.assertRaises(ValueError):
            self.s._nova_pasta_de_cliente({"pasta": str(fora)})


class DriveLinkTests(unittest.TestCase):
    def test_id_pela_listagem_da_pasta_mae_quando_stat_nao_traz(self):
        from haizen.central import drive_link

        def rodar(cmd, **k):
            if "--stat" in cmd:
                return subprocess.CompletedProcess(cmd, 0, json.dumps({"Name": "79 - Match Jobs", "IsDir": True}), "")
            return subprocess.CompletedProcess(cmd, 0, json.dumps([{"Name": "79 - Match Jobs", "ID": "XYZ", "IsDir": True}]), "")
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {"HAIZEN_RAIZ_DRIVE": d}), \
                patch.object(drive_link.subprocess, "run", side_effect=rodar):
            (Path(d) / "CLIENTES" / "79 - Match Jobs").mkdir(parents=True)
            drive_link._CACHE.clear()
            self.assertEqual(drive_link.link(Path(d) / "CLIENTES" / "79 - Match Jobs"),
                             "https://drive.google.com/drive/folders/XYZ")

    def test_link_da_pasta_e_do_arquivo_ainda_nao_enviado(self):
        from haizen.central import drive_link
        with tempfile.TemporaryDirectory() as d:
            raiz = Path(d)
            (raiz / "CLIENTES" / "79 - Match Jobs").mkdir(parents=True)
            novo = raiz / "CLIENTES" / "79 - Match Jobs" / "novo.pdf"
            novo.write_bytes(b"x")
            ids = {"CLIENTES/79 - Match Jobs": {"ID": "PASTA123", "IsDir": True}}

            def rodar(cmd, **k):
                rel = cmd[-1].split(":", 1)[1]
                if rel in ids:
                    return subprocess.CompletedProcess(cmd, 0, json.dumps(ids[rel]), "")
                return subprocess.CompletedProcess(cmd, 3, "", "not found")
            with patch.dict(os.environ, {"HAIZEN_RAIZ_DRIVE": d}), patch.object(drive_link.subprocess, "run", side_effect=rodar):
                drive_link._CACHE.clear()
                self.assertEqual(drive_link.link(raiz / "CLIENTES" / "79 - Match Jobs"),
                                 "https://drive.google.com/drive/folders/PASTA123")
                self.assertEqual(drive_link.link(novo), "https://drive.google.com/drive/folders/PASTA123")
                with self.assertRaises(ValueError):
                    drive_link.link("/etc")
                ids.clear()
                drive_link._CACHE.clear()
                with self.assertRaises(RuntimeError) as e:
                    drive_link.link(raiz / "CLIENTES" / "79 - Match Jobs")
                self.assertIn("not found", str(e.exception))


if __name__ == "__main__":
    unittest.main()

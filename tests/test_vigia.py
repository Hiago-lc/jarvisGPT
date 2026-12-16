import os
import tempfile
import time
import unittest
from unittest import mock


class VigiaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"JARVIS_DATA_DIR": self.tmp.name, "HAIZEN_RAIZ_DRIVE": ""})
        self.env.start()
        from haizen import vigia
        self.v = vigia

    def tearDown(self):
        self.env.stop(); self.tmp.cleanup()

    def test_avisa_quando_cai_e_quando_volta(self):
        v = self.v
        avisos = []
        with mock.patch.object(v, "avisar", side_effect=lambda t, x, u=True: avisos.append((t, u))), \
                mock.patch.object(v, "verificar", return_value={"drive": "O Google Drive travou"}):
            v.rodada(); v.rodada()                       # o mesmo problema não repete o aviso
        with mock.patch.object(v, "avisar", side_effect=lambda t, x, u=True: avisos.append((t, u))), \
                mock.patch.object(v, "verificar", return_value={}):
            v.rodada()
        self.assertEqual(avisos, [("Drive com problema", True), ("Drive normal de novo", False)])

    def test_saude_publica_sem_detalhes(self):
        v = self.v
        with mock.patch.object(v, "avisar"), mock.patch.object(v, "verificar", return_value={"backup": "x"}):
            v.rodada()
        corpo, cod = v.saude_publica()
        self.assertEqual((cod, corpo["ok"], corpo["problemas"]), (200, True, ["backup"]))
        with mock.patch.object(v, "avisar"), mock.patch.object(v, "verificar", return_value={"drive": "texto com caminho /srv"}):
            v.rodada()
        corpo, cod = v.saude_publica()
        self.assertEqual(cod, 503)
        self.assertNotIn("/srv", str(corpo))

    def test_fila_travada_e_disco(self):
        from haizen import store
        t = store.criar_trabalho("video", "x", "claude", None)
        store.atualizar(t["id"], status="executando")
        with store.conexao() as con:
            con.execute("UPDATE trabalhos SET atualizado_em=? WHERE id=?", (time.time() - 4 * 3600, t["id"]))
        self.assertIn("mais de 3 h", self.v._fila())
        with mock.patch("shutil.disk_usage", return_value=mock.Mock(total=100e9, free=1e9)):
            self.assertIn("Pouco espaço", self.v._disco())


if __name__ == "__main__":
    unittest.main()

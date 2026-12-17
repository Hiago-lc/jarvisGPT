import tempfile
import unicodedata
import unittest
from unittest import mock


class BuscaDeAnexosTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.p = mock.patch("core.data_paths.data_dir", return_value=self.dir.name)
        self.p.start()
        from haizen.central import anexos
        self.a = anexos
        self.s = anexos.salvar(unicodedata.normalize("NFD", "02 – Stories 1080×1920 – Prova social ação.png"), b"png")

    def tearDown(self):
        self.p.stop()
        self.dir.cleanup()

    def test_nome_redigitado_pelo_agente_ainda_acha(self):
        aid = self.s["id"]
        raiz = self.a.pasta()
        for ref in (aid, f"[anexo:{aid}]", str(raiz / aid),
                    str(raiz / f"{aid[:19]}-02 - Stories 1080x1920 - Prova social ação.png"),   # × virou x, – virou -
                    "02 - Stories 1080x1920 - Prova social ação.png"):                           # só o nome original
            self.assertEqual(self.a.caminho(ref).name, aid, ref)

    def test_fora_da_pasta_e_inexistente_nao_passam(self):
        for ref in ("/etc/passwd", "../../segredo.png", "20200101-000000-000-nada.png"):
            with self.assertRaises(KeyError):
                self.a.caminho(ref)

    def test_trafego_usa_a_mesma_busca(self):
        from haizen import trafego
        self.assertTrue(trafego._caminho_peca("02 - Stories 1080x1920 - Prova social ação.png").endswith(self.s["id"]))
        with self.assertRaisesRegex(ValueError, "mande de novo"):
            trafego._caminho_peca("outro arquivo.png")


if __name__ == "__main__":
    unittest.main()


class MidiaEPastaTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.p = mock.patch("core.data_paths.data_dir", return_value=self.dir.name)
        self.p.start()
        from haizen.central import anexos
        self.s = anexos.salvar("01 - Chapecó SC - Reels Stories Shorts 1080x1920.mp4", b"mp4")

    def tearDown(self):
        self.p.stop()
        self.dir.cleanup()

    def test_ferramenta_de_midia_acha_id_com_espaco_e_acento(self):
        from haizen.googleads import midia
        self.assertEqual(midia.arquivo(self.s["id"]).name, self.s["id"])
        self.assertEqual(midia.arquivo(f"[anexo:{self.s['id']}]").name, self.s["id"])
        self.assertEqual(midia.arquivo("01 - Chapeco SC - Reels Stories Shorts 1080x1920.mp4".replace("Chapeco", "Chapecó")).name, self.s["id"])

    def test_pasta_com_uma_peca_vale_e_com_varias_pergunta(self):
        from pathlib import Path
        from haizen import trafego
        from haizen.central import anexos
        pasta = anexos.pasta()
        self.assertTrue(trafego._caminho_peca(str(pasta)).endswith(".mp4"))
        anexos.salvar("outro.png", b"png")
        with self.assertRaisesRegex(ValueError, "diga qual"):
            trafego._caminho_peca(str(pasta))


class EnvioEmPedacosTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.p = mock.patch("core.data_paths.data_dir", return_value=self.dir.name)
        self.p.start()
        from haizen.central import anexos
        self.a = anexos

    def tearDown(self):
        self.p.stop()
        self.dir.cleanup()

    def test_partes_fora_de_ordem_e_repetidas_montam_o_arquivo(self):
        dados = bytes(range(256)) * 100
        e = self.a.iniciar_envio("KHOTZ.mp4", len(dados))
        self.a.gravar_parte(e["upload"], 10000, dados[10000:])
        self.a.gravar_parte(e["upload"], 0, dados[:10000])
        self.a.gravar_parte(e["upload"], 0, dados[:10000])          # a mesma parte de novo (rede caiu) não estraga
        d = self.a.concluir_envio(e["upload"])
        self.assertEqual(self.a.caminho(d["id"]).read_bytes(), dados)
        self.assertEqual(d["nome"], "KHOTZ.mp4")
        with self.assertRaises(ValueError):
            self.a.concluir_envio(e["upload"])                     # o envio acabou

    def test_incompleto_grande_demais_e_token_invalido(self):
        e = self.a.iniciar_envio("v.mp4", 100)
        self.a.gravar_parte(e["upload"], 0, b"x" * 50)
        with self.assertRaisesRegex(ValueError, "incompleto"):
            self.a.concluir_envio(e["upload"])
        with self.assertRaises(ValueError):
            self.a.gravar_parte(e["upload"], 90, b"x" * 20)        # passa do tamanho
        with self.assertRaisesRegex(ValueError, "grande demais"):
            self.a.iniciar_envio("v.mp4", 3_000_000_000)
        for t in ("../../etc/passwd", "abc"):
            with self.assertRaises(ValueError):
                self.a.gravar_parte(t, 0, b"x")
        with self.assertRaises(KeyError):
            self.a.caminho(".parciais")                             # a pasta de parciais não é anexo

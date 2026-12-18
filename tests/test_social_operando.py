import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        base = Path(self.dir.name)
        self.env = mock.patch.dict(os.environ, {"JARVIS_DATA_DIR": str(base / "dados"), "HAIZEN_DB": str(base / "h.db"),
                                                "HAIZEN_SOCIAL_AGENDA": "0"})
        self.env.start()
        (base / "dados").mkdir()
        import haizen.social as social
        from haizen.social import engajamento, instagram
        self.s, self.e, self.ig = social, engajamento, instagram
        social._gravar({**social.config(), "ig_id": "17", "page_id": "9", "username": "haizen"})
        self.posts = []
        self.gets = {}
        self.postados = []
        self.p1 = mock.patch.object(instagram, "posts", side_effect=lambda ig, n, com_insights=True: self.posts)
        self.p2 = mock.patch.object(instagram, "_get", side_effect=lambda caminho, tk=None, **kw: self.gets.get(caminho, {}))
        self.p3 = mock.patch.object(instagram, "_post", side_effect=lambda caminho, tk=None, **kw: self.postados.append((caminho, kw)) or {"id": "x"})
        self.p4 = mock.patch.object(instagram, "token", return_value="tk")
        for p in (self.p1, self.p2, self.p3, self.p4):
            p.start()

    def tearDown(self):
        for p in (self.p1, self.p2, self.p3, self.p4):
            p.stop()
        self.env.stop()
        self.dir.cleanup()


class ComentariosTests(Base):
    def _carregar(self):
        self.posts = [{"id": "m1", "comments_count": 3, "permalink": "https://instagram.com/p/1", "caption": "Case da padaria"}]
        self.gets["m1/comments"] = {"data": [
            {"id": "c1", "username": "ana", "text": "Que trabalho lindo!", "timestamp": "2026-12-16T10:00:00+0000"},
            {"id": "c2", "username": "joao", "text": "Quanto custa um site?", "timestamp": "2026-12-16T11:00:00+0000"},
            {"id": "c3", "username": "x", "text": "promova seu perfil bit.ly/x", "timestamp": "2026-12-16T12:00:00+0000"},
            {"id": "c4", "username": "bia", "text": "amei", "timestamp": "2026-12-16T12:00:00+0000",
             "replies": {"data": [{"username": "haizen", "text": "obrigado"}]}},
            {"id": "c5", "username": "haizen", "text": "nosso próprio comentário"}]}
        return self.e.sincronizar_comentarios()

    def test_puxa_so_os_novos_e_ignora_os_ja_respondidos_e_os_nossos(self):
        self.assertEqual(self._carregar(), 3)
        self.assertEqual(self._carregar(), 0)                    # não duplica
        ids = {c["id"] for c in self.e.comentarios(("novo",))}
        self.assertEqual(ids, {"c1", "c2", "c3"})

    def test_respostas_aprovar_curte_e_responde_spam_so_oculta(self):
        self._carregar()
        visto = {}

        def chamar(p):
            visto["p"] = p
            return {"respostas": [
                {"id": "c1", "tipo": "elogio", "delicado": False, "acao": "responder", "resposta": "Obrigado, @ana!"},
                {"id": "c2", "tipo": "lead", "delicado": False, "acao": "responder", "resposta": "Te chamamos no direct!"},
                {"id": "c3", "tipo": "spam", "acao": "ocultar", "resposta": ""},
                {"id": "zzz", "tipo": "elogio", "resposta": "invasor"}]}
        self.assertEqual(self.e.sugerir_respostas(chamar), 3)
        self.assertIn("Quanto custa um site?", visto["p"])
        self.assertEqual(self.postados, [])                       # nada sai sem aprovação
        self.e.executar("c1")
        self.assertIn(("17/likes", {"comment_id": "c1"}), self.postados)
        self.assertIn(("c1/replies", {"message": "Obrigado, @ana!"}), self.postados)
        self.e.executar("c3")
        self.assertIn(("c3", {"hide": "true"}), self.postados)
        self.assertEqual({c["id"] for c in self.e.comentarios()}, {"c2"})

    def test_responder_sozinho_so_os_simples(self):
        self._carregar()
        self.e.salvar_config({"responder_sozinho": True})
        self.e.sugerir_respostas(lambda p: {"respostas": [
            {"id": "c1", "tipo": "elogio", "acao": "responder", "resposta": "Valeu!"},
            {"id": "c2", "tipo": "lead", "acao": "responder", "resposta": "Chama no direct"},
            {"id": "c3", "tipo": "reclamacao", "acao": "responder", "resposta": "x"}]})
        respondidos = [c for c, kw in self.postados if c.endswith("/replies")]
        self.assertEqual(respondidos, ["c1/replies"])             # lead e reclamação esperam você


class EngajamentoTests(Base):
    def test_lista_limita_curtir_pela_api_e_tiktok_vira_busca(self):
        self.e.salvar_config({"referencias": "@padaria.sol, @cliente2", "engajamento_dia": 3})
        cand = [{"conta": "padaria.sol", "media_id": f"p{i}", "link": f"https://instagram.com/p/{i}", "legenda": "pão",
                 "tipo": "IMAGE", "curtidas": 10, "comentarios": 2} for i in range(6)]
        r = self.e.montar_lista(lambda p: {"instagram": [{"media_id": f"p{i}", "comentario": "Que capricho nesse pão!", "motivo": "cliente local"} for i in range(6)]
                                + [{"media_id": "inventado", "comentario": "x"}],
                                "tiktok": [{"busca": "#marketingdigital", "resumo": "vídeos de dicas", "comentario": "Boa!", "motivo": "nicho"}]},
                                candidatos=(cand, []))
        ig = [x for x in r["itens"] if x["rede"] == "instagram"]
        tt = [x for x in r["itens"] if x["rede"] == "tiktok"]
        self.assertEqual(len(ig), 3)                               # o limite do dia
        self.assertIn("tiktok.com/search?q=%23marketingdigital", tt[0]["link"])
        for x in ig:
            self.e.acao_engajamento(x["id"], "curtir")
        self.assertEqual([kw for c, kw in self.postados if c == "17/likes"][0], {"media_id": "p0"})
        with self.assertRaises(ValueError):
            self.e.acao_engajamento(tt[0]["id"], "curtir")       # TikTok não tem API de curtir

    def test_mural_e_ideia_vai_para_o_calendario(self):
        top = [{"conta": "ref", "seguidores": 1000, "link": "l", "tipo": "VIDEO", "produto": "REELS", "data": "2026-12-10",
                "legenda": "x", "interacoes": 90, "taxa": 9.0, "imagem": ""}]
        m = self.e.montar_mural(lambda p: {"padroes": ["gancho forte"], "ideias": [{"formato": "reels", "tema": "Bastidor de uma marca", "gancho": "Olha isso"}]},
                                perfis=top)
        self.assertEqual(m["top"][0]["taxa"], 9.0)
        item = self.e.ideia_para_calendario(0)
        self.assertEqual(item["tema"], "Bastidor de uma marca")
        self.assertEqual(item["status"], "ideia")


class TikTokTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        from cryptography.fernet import Fernet
        chave = Path(self.dir.name, "chave")
        chave.write_bytes(Fernet.generate_key())                 # como no servidor (/etc/jarvis/chave)
        self.env = mock.patch.dict(os.environ, {"JARVIS_DATA_DIR": self.dir.name, "HAIZEN_CHAVE_ARQUIVO": str(chave)})
        self.env.start()
        from haizen.social import tiktok
        self.t = tiktok

    def tearDown(self):
        self.env.stop()
        self.dir.cleanup()

    def test_chaves_criptografadas_autorizacao_e_rascunho(self):
        self.t.salvar_app("CHAVE123", "SEGREDO456", "contato@haizen")
        bruto = Path(self.dir.name, "tiktok.json").read_text()
        self.assertNotIn("SEGREDO456", bruto)
        url = self.t.url_autorizacao("https://atlas.x/tiktok/retorno")
        self.assertIn("client_key=CHAVE123", url)
        self.assertIn("video.upload", url)
        state = url.split("state=")[1]
        chamadas = []

        def http(metodo, u, corpo=None, cab=None, timeout=60):
            chamadas.append((metodo, u, corpo))
            if u.endswith("/oauth/token/"):
                return {"access_token": "AT", "refresh_token": "RT", "expires_in": 86400, "open_id": "o1", "scope": "user.info.basic,video.upload"}
            if "/user/info/" in u:
                return {"data": {"user": {"display_name": "HAIZEN"}}}
            if u.endswith("/inbox/video/init/"):
                return {"data": {"publish_id": "v_inbox~1", "upload_url": "https://upload.tiktok/x"}}
            return {}
        with mock.patch.object(self.t, "_http", side_effect=http):
            s = self.t.concluir(state, "CODE")
            self.assertTrue(s["conectado"])
            self.assertEqual(s["usuario"], "HAIZEN")
            self.assertNotIn('"AT"', Path(self.dir.name, "tiktok.json").read_text())
            video = Path(self.dir.name, "v.mp4")
            video.write_bytes(b"0" * 1000)
            with mock.patch("urllib.request.urlopen") as up, mock.patch.object(self.t, "acompanhar") as seguir:
                up.return_value.__enter__.return_value = mock.Mock()
                r = self.t.enviar_rascunho(video, "Reels da semana")
            seguir.assert_called_once_with("v_inbox~1")
            self.assertIn("Caixa de entrada", r["aviso"])
            put = up.call_args[0][0]
            self.assertEqual(put.get_header("Content-range"), "bytes 0-999/1000")
        init = json.loads(next(c[2] for c in chamadas if c[1].endswith("/inbox/video/init/")))
        self.assertEqual(init["source_info"], {"source": "FILE_UPLOAD", "video_size": 1000, "chunk_size": 1000, "total_chunk_count": 1})
        self.assertEqual(r["publish_id"], "v_inbox~1")
        self.assertEqual(self.t.situacao()["envios"][0]["referencia"], "Reels da semana")
        with self.assertRaises(ValueError):
            self.t.concluir(state, "CODE")                       # state só vale uma vez

    def test_status_recusado_mostra_o_motivo(self):
        self.t._gravar({"access_token": "x", "vence": 9e12, "envios": [{"publish_id": "p1", "status": "PROCESSING_UPLOAD"}]})
        with mock.patch.object(self.t, "_token", return_value="T"), \
                mock.patch.object(self.t, "_http", return_value={"data": {"status": "FAILED", "fail_reason": "frame_rate_check_failed"}}):
            r = self.t.status("p1")
        self.assertEqual(r["status"], "FAILED")
        self.assertIn("quadros", r["motivo"])
        self.assertIn("quadros", self.t.situacao()["envios"][0]["motivo"])

    def test_limite_de_pendentes(self):
        import time as _t
        agora = _t.time()
        envios = [{"publish_id": f"p{i}", "status": "SEND_TO_USER_INBOX", "quando": agora - 60} for i in range(4)]
        envios += [{"publish_id": "ok", "status": "PUBLISH_COMPLETE", "quando": agora},
                   {"publish_id": "velho", "status": "SEND_TO_USER_INBOX", "quando": agora - 90000}]
        self.t._gravar({"access_token": "x", "vence": 9e12, "envios": envios})
        self.assertEqual(self.t.situacao()["pendentes"], 4)
        envios.append({"publish_id": "p5", "status": "PROCESSING_UPLOAD", "quando": agora})
        self.t._gravar({"access_token": "x", "vence": 9e12, "envios": envios})
        video = Path(self.dir.name, "v.mp4")
        video.write_bytes(b"x" * 10)
        with self.assertRaisesRegex(ValueError, "5 vídeos"):
            self.t.enviar_rascunho(video, "outro")

    def test_pedacos(self):
        self.assertEqual(self.t.pedacos(5_000_000), (5_000_000, 1))
        self.assertEqual(self.t.pedacos(150 * 1024 * 1024), (10 * 1024 * 1024, 15))

    def test_paginas_publicas(self):
        from haizen.social import paginas
        self.t.salvar_app("", "", "contato@haizen.com")
        self.assertIn("contato@haizen.com", paginas.html("privacidade"))
        self.assertIn("rascunho", paginas.html("termos"))


if __name__ == "__main__":
    unittest.main()

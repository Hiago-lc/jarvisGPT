import io
import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch


def _zip_repo() -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n in ("frontend-design", "docx", "canvas-design"):
            z.writestr(f"skills-main/skills/{n}/SKILL.md", f"---\nname: {n}\ndescription: desc {n}\n---\ncorpo")
        z.writestr("skills-main/skills/docx/scripts/x.py", "print(1)")
    return b.getvalue()


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class SkillsTests(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.env = patch.dict(os.environ, {"JARVIS_DATA_DIR": str(self.d / "dados")})
        self.env.start()
        (self.d / "dados").mkdir()
        from haizen import skills
        self.s = skills
        self.home = patch.object(skills, "pasta_skills", return_value=self.d / "home" / ".claude" / "skills")
        self.home.start()

    def tearDown(self):
        self.home.stop()
        self.env.stop()

    def test_instala_do_repositorio_e_aponta_o_que_falta(self):
        with patch.object(self.s.urllib.request, "urlopen", return_value=Resp(_zip_repo())):
            r = self.s.instalar(["frontend-design", "docx", "pptx"])
        self.assertEqual(r["instaladas"], ["frontend-design", "docx"])
        self.assertEqual(r["faltando"], ["pptx"])
        self.assertTrue((self.s.pasta_skills() / "docx" / "scripts" / "x.py").is_file())
        self.assertEqual(self.s.instaladas(), ["docx", "frontend-design"])

    def test_agente_recebe_so_as_dele_e_instaladas(self):
        with patch.object(self.s.urllib.request, "urlopen", return_value=Resp(_zip_repo())):
            self.s.instalar(["frontend-design", "docx"])
        linhas = "\n".join(self.s.instrucoes("dev"))
        self.assertIn("frontend-design", linhas)
        self.assertNotIn("`docx`", linhas)               # dev não tem docx por padrão
        self.s.definir("dev", ["docx"])
        self.assertIn("`docx`", "\n".join(self.s.instrucoes("dev")))
        self.assertEqual(self.s.instrucoes("video"), [])

    def test_estado_lista_catalogo(self):
        e = self.s.estado()
        self.assertIn("frontend-design", [x["nome"] for x in e["skills"]])
        self.assertIn("dev", e["agentes"])

    def test_skill_entra_no_claude_md_e_nas_permissoes(self):
        from haizen import executor
        self.assertIn("Skill", executor.PERMISSOES)
        with patch.object(self.s.urllib.request, "urlopen", return_value=Resp(_zip_repo())):
            self.s.instalar(["frontend-design"])
        md = executor.instrucoes_da_pasta(self.d / "t", None, None, "dev")
        self.assertIn("## Skills", md)

    def test_departamentos_tem_equipe_e_skills(self):
        from haizen import agentes
        e = self.s.estado()
        self.assertEqual(len(e["departamentos"]), 7)
        existentes = {a.nome for a in agentes.listar()}
        for d in e["departamentos"]:
            self.assertGreaterEqual(len(d["agentes"]), 2, d["nome"])
            self.assertGreaterEqual(len(d["skills"]), 6, d["nome"])
        for nome, info in self.s.CATALOGO.items():
            self.assertLessEqual(set(info["agentes"]), existentes, nome)          # nenhuma skill para agente que não existe
            self.assertEqual(len(info["agentes"]), len(set(info["agentes"])), nome)
        for _, (_, ags) in agentes.DEPARTAMENTOS.items():
            self.assertLessEqual(set(ags), existentes)

    def test_repositorios_da_comunidade_sao_travados_na_versao_revisada(self):
        import re
        for f, (_, versao) in self.s._REVISADOS.items():
            self.assertRegex(versao, re.compile(r"^[0-9a-f]{40}$"))
            self.assertIn(versao, self.s.FONTES[f][0])

    def test_quem_ja_salvou_escolha_recebe_as_novas(self):
        import json
        self.s._arq_config().write_text(json.dumps({"dev": ["pdf"]}), encoding="utf-8")
        dev = self.s.config()["dev"]
        self.assertIn("systematic-debugging", dev)
        self.assertNotIn("webapp-testing", dev)              # essa já existia e você tinha tirado

    def test_context7_so_para_quem_usa(self):
        from haizen import executor
        for ag, tem in (("dev", True), ("redator", False)):
            pasta = self.d / ag
            pasta.mkdir()
            (pasta / "CLAUDE.md").write_text(executor.instrucoes_da_pasta(pasta, None, None, ag), encoding="utf-8")
            cfg = json.loads(executor._config_mcp_producao(pasta).read_text(encoding="utf-8"))
            self.assertEqual("context7" in cfg["mcpServers"], tem, ag)

    def test_copia_traz_os_arquivos_do_plugin_e_deixa_os_testes(self):
        plug = self.d / "small-business"
        src = plug / "skills" / "caixa"
        (src / "reference").mkdir(parents=True)
        (src / "tests").mkdir()
        (src / "tests" / "t.py").write_text("x")
        (plug / "shared").mkdir()
        (plug / "shared" / "moeda.md").write_text("reais")
        (src / "SKILL.md").write_text("veja ../../shared/moeda.md e ../../../fora.md")
        (src / "reference" / "a.md").write_text("[x](../../../shared/moeda.md)")
        alvo = self.d / "home" / "caixa"
        alvo.parent.mkdir(parents=True, exist_ok=True)
        self.s._copiar_skill(src, alvo)
        self.assertFalse((alvo / "tests").exists())
        self.assertIn("veja _plugin/shared/moeda.md e ../../../fora.md", (alvo / "SKILL.md").read_text())
        self.assertIn("(../_plugin/shared/moeda.md)", (alvo / "reference" / "a.md").read_text())
        self.assertEqual((alvo / "_plugin" / "shared" / "moeda.md").read_text(), "reais")


if __name__ == "__main__":
    unittest.main()

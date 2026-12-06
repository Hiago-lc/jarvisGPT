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


if __name__ == "__main__":
    unittest.main()

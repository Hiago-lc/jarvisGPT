import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core import wake_word


class HeyAtlasTests(unittest.TestCase):
    def test_sem_modelo_proprio_usa_hey_jarvis(self):
        with tempfile.TemporaryDirectory() as d, mock.patch("memory.config_manager.CONFIG_DIR", Path(d)), \
                mock.patch.dict(os.environ, {"ATLAS_WAKE_MODEL": ""}):
            self.assertIsNone(wake_word.custom_model())
            self.assertEqual(wake_word.wake_phrase(), "Hey Jarvis")

    def test_modelo_na_pasta_wake_vira_hey_atlas(self):
        with tempfile.TemporaryDirectory() as d, mock.patch("memory.config_manager.CONFIG_DIR", Path(d)), \
                mock.patch.dict(os.environ, {"ATLAS_WAKE_MODEL": ""}):
            (Path(d) / "wake").mkdir()
            (Path(d) / "wake" / "hey_atlas.onnx").write_bytes(b"x")
            self.assertEqual(wake_word.custom_model().name, "hey_atlas.onnx")
            self.assertEqual(wake_word.wake_phrase(), "Hey Atlas")

    def test_variavel_de_ambiente_tem_prioridade(self):
        with tempfile.NamedTemporaryFile(suffix=".tflite") as f, mock.patch.dict(os.environ, {"ATLAS_WAKE_MODEL": f.name}):
            self.assertEqual(str(wake_word.custom_model()), f.name)


if __name__ == "__main__":
    unittest.main()

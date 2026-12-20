"""Unit tests for ModelManager and VoiceAgent CPU fallback behavior."""

import io
from pathlib import Path
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import wave

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.services.agents.voice import VoiceAgent
from backend.app.services.model_manager import ModelManager, ModelUnavailableError
from backend.app.services.phoneme_recognition import PronunciationModelUnavailable


def _wav_bytes(sample: int = 500) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        wav.writeframes(struct.pack("<hh", sample, -sample) * 800)
    return buf.getvalue()


class TestModelManager(unittest.TestCase):
    def test_ensure_model_file_missing_without_repo_raises(self):
        manager = ModelManager()
        with self.assertRaises(ModelUnavailableError):
            manager.ensure_model_file("nonexistent/model.gguf")

    def test_get_onnx_session_caches_session(self):
        manager = ModelManager()
        with tempfile.TemporaryDirectory() as tmpdir:
            model_file = Path(tmpdir) / "dummy.onnx"
            model_file.write_bytes(b"onnx")
            fake_session = Mock()
            with patch("onnxruntime.InferenceSession", return_value=fake_session) as mock_cls:
                first = manager.get_onnx_session("test_onnx", model_file, threads=2)
                second = manager.get_onnx_session("test_onnx", model_file, threads=2)

            self.assertIs(first, fake_session)
            self.assertIs(second, fake_session)
            mock_cls.assert_called_once()
            self.assertEqual(manager.get_status()["onnx"], ["test_onnx"])

    def test_get_llama_model_lru_eviction(self):
        manager = ModelManager(max_loaded_llms=1)
        with tempfile.TemporaryDirectory() as tmpdir:
            model_a = Path(tmpdir) / "a.gguf"
            model_b = Path(tmpdir) / "b.gguf"
            model_a.write_bytes(b"a")
            model_b.write_bytes(b"b")

            llm_a = Mock()
            llm_b = Mock()
            with patch("llama_cpp.Llama", side_effect=[llm_a, llm_b]):
                loaded_a = manager.get_llama_model("llm_a", model_a)
                self.assertIs(loaded_a, llm_a)
                self.assertEqual(manager.get_status()["llms"], ["llm_a"])

                loaded_b = manager.get_llama_model("llm_b", model_b)
                self.assertIs(loaded_b, llm_b)
                self.assertEqual(manager.get_status()["llms"], ["llm_b"])

            self.assertTrue(manager.unload_model("llm_b"))
            self.assertEqual(manager.get_status()["llms"], [])


class TestVoiceAgentFallbacks(unittest.TestCase):
    def test_check_speech_uses_whisper_fallback_when_openpronounce_unavailable(self):
        agent = VoiceAgent()
        recognizer = Mock()
        recognizer.recognize.side_effect = PronunciationModelUnavailable()
        agent._recognizer = recognizer

        fake_whisper = Mock()
        fake_whisper.transcribe.return_value = ([SimpleNamespace(text="cup")], None)
        fake_manager = Mock()
        fake_manager.get_whisper_model.return_value = fake_whisper

        with patch("backend.app.services.agents.voice.get_model_manager", return_value=fake_manager):
            result = agent.check_speech("cup", _wav_bytes())

        self.assertEqual(result.score, 100)
        self.assertIn("khớp", result.feedback)

    def test_check_speech_raises_unavailable_if_primary_and_fallback_missing(self):
        agent = VoiceAgent()
        recognizer = Mock()
        recognizer.recognize.side_effect = PronunciationModelUnavailable()
        agent._recognizer = recognizer

        fake_manager = Mock()
        fake_manager.get_whisper_model.side_effect = ModelUnavailableError("missing")

        with patch("backend.app.services.agents.voice.get_model_manager", return_value=fake_manager):
            with self.assertRaises(PronunciationModelUnavailable):
                agent.check_speech("cup", _wav_bytes())

    def test_tts_uses_piper_first_and_falls_back_to_gtts(self):
        agent = VoiceAgent()

        fake_voice = Mock()
        def fake_synthesize(text, wav_file):
            wav_file.setnchannels(1)
            wav_file.setsampwidth(2)
            wav_file.setframerate(22050)
            wav_file.writeframes(b"\x00\x00" * 10)
        fake_voice.synthesize_wav.side_effect = fake_synthesize

        fake_manager = Mock()
        fake_manager.get_piper_voice.return_value = fake_voice

        with patch("backend.app.services.agents.voice.get_model_manager", return_value=fake_manager):
            audio = agent.convert_text_to_speech("hello", language="en")
        self.assertTrue(audio.startswith(b"RIFF"))

        fake_manager.get_piper_voice.side_effect = ModelUnavailableError("no piper")
        fake_gtts = Mock()
        fake_gtts.write_to_fp.side_effect = lambda fp: fp.write(b"MP3DATA")
        with (
            patch("backend.app.services.agents.voice.get_model_manager", return_value=fake_manager),
            patch("backend.app.services.agents.voice.gTTS", return_value=fake_gtts),
        ):
            fallback_audio = agent.convert_text_to_speech("hello", language="en")
        self.assertEqual(fallback_audio, b"MP3DATA")


if __name__ == "__main__":
    unittest.main()


"""Unit tests and CPU smoke test for local GGUF Agent, TeacherAgent, and ChatAgent."""

import os
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import Mock, patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.core.settings import MODEL_DIR, TEACHER_FALLBACK_FILE
from backend.app.services.agents.base import Agent
from backend.app.services.agents.chat import ChatAgent, UNAVAILABLE_REPLY
from backend.app.services.agents.teacher import TeacherAgent
from backend.app.services.model_manager import ModelUnavailableError, get_model_manager


class TestLocalCpuAgents(unittest.TestCase):
    def test_base_agent_allows_missing_gemini_key_in_local_cpu_mode(self):
        with patch.dict("os.environ", {"AI_RUNTIME_MODE": "local_cpu", "API_KEY_GEMINI": ""}):
            with patch("backend.app.services.agents.base.API_KEY_GEMINI", ""):
                agent = Agent()
                self.assertEqual(agent.runtime_mode, "local_cpu")
                self.assertIsNone(agent.native_client)

        with patch.dict("os.environ", {"AI_RUNTIME_MODE": "cloud_api", "API_KEY_GEMINI": ""}):
            with patch("backend.app.services.agents.base.API_KEY_GEMINI", ""):
                with self.assertRaises(ValueError):
                    Agent()

    def test_teacher_agent_routes_to_local_cpu_when_enabled(self):
        with patch.dict("os.environ", {"AI_RUNTIME_MODE": "local_cpu"}):
            teacher = TeacherAgent()
            fake_llm = Mock()
            fake_llm.create_chat_completion.return_value = {
                "choices": [{"message": {"content": "Local CPU Lesson [QUIZ_START]{}[QUIZ_END]"}}]
            }
            with patch.object(teacher, "_load_local_llm", return_value=("teacher_fallback", fake_llm)):
                reply = teacher.generate_learning_content(["cup"])
            self.assertIn("Local CPU Lesson", reply)
            fake_llm.create_chat_completion.assert_called_once()

    def test_chat_agent_streams_local_cpu_and_reports_provider(self):
        fake_llm = Mock()
        fake_llm.create_chat_completion.return_value = iter([
            {"choices": [{"delta": {"content": "Xin "}}]},
            {"choices": [{"delta": {"content": "chào!"}}]},
        ])
        report = Mock()
        with (
            patch.dict("os.environ", {"AI_RUNTIME_MODE": "local_cpu", "CHAT_PROVIDER": ""}),
            patch.object(Agent, "_load_local_llm", return_value=("qwen_shared", fake_llm)),
        ):
            chunks = list(ChatAgent().stream_response(
                [{"role": "user", "content": "Explain present simple"}],
                on_provider=report,
            ))
        self.assertEqual("".join(chunks), "Xin chào!")
        report.assert_called_once_with("local_cpu", "qwen_shared")

    def test_chat_agent_local_cpu_returns_unavailable_without_external_calls(self):
        with (
            patch.dict("os.environ", {"AI_RUNTIME_MODE": "local_cpu", "CHAT_PROVIDER": ""}),
            patch.object(Agent, "_load_local_llm", side_effect=ModelUnavailableError("no local model")),
        ):
            reply = ChatAgent().generate_response([{"role": "user", "content": "Explain grammar"}])
        self.assertEqual(reply, UNAVAILABLE_REPLY)

    @unittest.skipUnless((MODEL_DIR / TEACHER_FALLBACK_FILE).is_file(), "Local Qwen GGUF model not present")
    def test_real_qwen_cpu_smoke_inference(self):
        """Verify real CPU inference with the installed Qwen2.5-1.5B GGUF model."""
        with patch.dict("os.environ", {"AI_RUNTIME_MODE": "local_cpu"}):
            agent = Agent()
            start = time.perf_counter()
            reply = agent.generate_local_chat(
                [{"role": "user", "content": "Give the IPA of 'cup' in one short line."}],
                model_candidates=[("qwen_shared", TEACHER_FALLBACK_FILE, None, None)],
                max_tokens=32,
                temperature=0.2,
            )
            elapsed = time.perf_counter() - start
            self.assertTrue(bool(reply.strip()))
            self.assertLess(elapsed, 30.0)
            get_model_manager().unload_model("qwen_shared")


if __name__ == "__main__":
    unittest.main()


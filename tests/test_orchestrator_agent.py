"""Unit tests for OrchestratorAgent intent routing, pipeline coordination, and fallback tracing."""

import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.main import app
from backend.app.services.agents import OrchestratorAgent
from backend.app.services.agents.teacher import ReflectionReport


class TestOrchestratorAgent(unittest.TestCase):
    def test_route_user_intent_covers_all_multimodal_and_text_paths(self):
        orch = OrchestratorAgent()

        vid = orch.route_user_intent(has_video=True)
        self.assertEqual(vid.target_agent, "MouthAssessment")
        self.assertIn("VoiceAgent", vid.secondary_agents)

        img = orch.route_user_intent(has_image=True)
        self.assertEqual(img.target_agent, "DetectAgent")
        self.assertIn("TeacherAgent", img.secondary_agents)

        aud = orch.route_user_intent(has_audio=True)
        self.assertEqual(aud.target_agent, "VoiceAgent")

        lesson = orch.route_user_intent("Hãy tạo bài học và câu hỏi trắc nghiệm về đồ dùng học tập")
        self.assertEqual(lesson.target_agent, "TeacherAgent")

        chat = orch.route_user_intent("Làm sao phát âm âm /θ/?")
        self.assertEqual(chat.target_agent, "ChatAgent")

    def test_run_image_learning_pipeline_traces_detect_and_teacher_handoff(self):
        fake_vision = Mock()
        fake_vision.detect_hybrid.return_value = (
            ["cup"],
            "/tmp/cup_result.jpg",
            [{"id": 1, "label": "cup"}],
            {"scene": "Kitchen"},
        )
        quiz = {"mode": "single", "questions": [{"id": 1, "question": "Q?", "options": ["A", "B"], "answer": "A"}]}
        fake_teacher = Mock()
        fake_teacher.generate_learning_content_with_reflection.return_value = (
            f"Lesson about cup /kʌp/\n[QUIZ_START]\n{json.dumps(quiz)}\n[QUIZ_END]",
            ReflectionReport(passed=True, issues=[], attempts=1, used_fallback=False),
        )

        orch = OrchestratorAgent(
            vision_provider=lambda: fake_vision,
            teacher_provider=lambda: fake_teacher,
        )
        result = orch.run_image_learning_pipeline("/tmp/cup.jpg", scan_mode="fast")

        self.assertEqual(result["labels"], ["cup"])
        self.assertEqual(result["quiz_data"]["mode"], "single")
        trace = result["orchestration"]
        self.assertEqual(trace["workflow"], "visual_vocabulary_learning")
        self.assertEqual(trace["agent_path"], ["DetectAgent", "TeacherAgent"])
        self.assertEqual(trace["steps"][0]["status"], "ok")
        self.assertEqual(trace["steps"][1]["status"], "ok")
        self.assertTrue(trace["steps"][1]["details"]["reflection_passed"])

    def test_run_image_learning_pipeline_recovers_with_offline_fallback(self):
        fake_vision = Mock()
        fake_vision.detect_hybrid.return_value = (
            ["cup"],
            "/tmp/cup_result.jpg",
            [{"id": 1, "label": "cup"}],
            {"scene": "Kitchen"},
        )
        fake_teacher = Mock()
        fake_teacher.generate_learning_content_with_reflection.side_effect = RuntimeError("LLM error")
        fake_teacher.build_offline_lesson.return_value = "Offline lesson [QUIZ_START]{\"mode\":\"single\"}[QUIZ_END]"

        orch = OrchestratorAgent(
            vision_provider=lambda: fake_vision,
            teacher_provider=lambda: fake_teacher,
        )
        result = orch.run_image_learning_pipeline("/tmp/cup.jpg")

        self.assertIn("Offline lesson", result["lesson_text"])
        self.assertEqual(result["orchestration"]["steps"][1]["status"], "fallback")
        self.assertEqual(result["orchestration"]["steps"][1]["action"], "build_offline_lesson")

    def test_orchestrate_status_endpoint(self):
        with TestClient(app) as client:
            resp = client.get("/api/v1/orchestrate/status")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["orchestrator"], "OrchestratorAgent")
        self.assertIn("DetectAgent", body["specialists"])
        self.assertIn("models", body)


if __name__ == "__main__":
    unittest.main()

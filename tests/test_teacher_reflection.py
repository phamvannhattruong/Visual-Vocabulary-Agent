"""Unit tests for TeacherAgent Critic -> Self-Reflection loop."""

import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.services.agents.teacher import TeacherAgent, critique_lesson


def _valid_single_lesson(word: str = "cup") -> str:
    quiz = {
        "mode": "single",
        "questions": [
            {
                "id": 1,
                "type": "comprehension",
                "question": f"Which sentence uses '{word}'?",
                "options": [f"I drink tea from a {word}.", "I fly a mountain."],
                "answer": f"I drink tea from a {word}.",
                "explanation": "Correct usage.",
            }
        ],
    }
    return f"### Lesson: {word}\n- IPA: /kʌp/\n- Nghĩa: Cái cốc\n[QUIZ_START]\n{json.dumps(quiz)}\n[QUIZ_END]"


def _valid_review_lesson(word: str = "bottle") -> str:
    quiz = {
        "mode": "review_challenge",
        "target_word": word,
        "questions": [
            {"id": 1, "type": "pronunciation", "question": "IPA?", "options": ["/ˈbɒtl/", "/bʌt/"], "answer": "/ˈbɒtl/"},
            {"id": 2, "type": "meaning", "question": "Meaning?", "options": ["Cái chai", "Cái bàn"], "answer": "Cái chai"},
            {
                "id": 3,
                "type": "synonym",
                "question": "Synonym?",
                "options": ["flask", "fork"],
                "answer": "flask",
                "synonym_lesson": {
                    "word": "flask",
                    "ipa": "/flɑːsk/",
                    "meaning_vn": "Bình nước",
                    "example": "He filled his flask.",
                },
            },
        ],
    }
    return f"### Review: {word}\n- IPA: /ˈbɒtl/\n[QUIZ_START]\n{json.dumps(quiz)}\n[QUIZ_END]"


class TestTeacherReflection(unittest.TestCase):
    def test_critique_catches_missing_quiz_mismatched_answer_and_missing_synonym_lesson(self):
        # Missing quiz & IPA
        issues_empty = critique_lesson("Short lesson about cup without quiz.", ["cup"])
        self.assertTrue(any("IPA" in i for i in issues_empty))
        self.assertTrue(any("QUIZ_START" in i for i in issues_empty))

        # Answer not in options
        bad_quiz = {
            "mode": "single",
            "questions": [
                {"id": 1, "type": "comprehension", "question": "Q?", "options": ["A", "B"], "answer": "C"}
            ],
        }
        bad_draft = f"### Lesson: cup\n- IPA: /kʌp/\n- Example sentence.\n[QUIZ_START]\n{json.dumps(bad_quiz)}\n[QUIZ_END]"
        issues_ans = critique_lesson(bad_draft, ["cup"])
        self.assertTrue(any("does not match any option" in i for i in issues_ans))

        # Review challenge missing synonym_lesson
        incomplete_review = {
            "mode": "review_challenge",
            "questions": [
                {"id": 1, "type": "pronunciation", "question": "Q1", "options": ["A", "B"], "answer": "A"},
                {"id": 2, "type": "meaning", "question": "Q2", "options": ["A", "B"], "answer": "A"},
                {"id": 3, "type": "synonym", "question": "Q3", "options": ["flask", "fork"], "answer": "flask"},
            ],
        }
        rev_draft = f"### Review bottle /ˈbɒtl/\nLet's review bottle!\n[QUIZ_START]\n{json.dumps(incomplete_review)}\n[QUIZ_END]"
        issues_rev = critique_lesson(rev_draft, ["bottle"], reviewed_objects=["bottle"])
        self.assertTrue(any("synonym_lesson" in i for i in issues_rev))

    def test_valid_first_draft_skips_reflection_retry(self):
        teacher = TeacherAgent()
        with patch.object(teacher, "generate_response", return_value=_valid_single_lesson("cup")) as gen:
            output, report = teacher.generate_learning_content_with_reflection(["cup"])
        self.assertTrue(report.passed)
        self.assertEqual(report.attempts, 1)
        self.assertFalse(report.used_fallback)
        self.assertEqual(gen.call_count, 1)
        self.assertIn("/kʌp/", output)

    def test_broken_draft_triggers_reflection_and_repairs_on_second_attempt(self):
        teacher = TeacherAgent()
        user_mem = {"known_vocabulary": ["bottle"], "total_lessons": 3, "learner_level": "A2"}
        broken_first = "### Review bottle\nOops no IPA and no quiz block!"
        repaired_second = _valid_review_lesson("bottle")

        with patch.object(teacher, "generate_response", side_effect=[broken_first, repaired_second]) as gen:
            output, report = teacher.generate_learning_content_with_reflection(["bottle"], user_memory=user_mem)

        self.assertTrue(report.passed)
        self.assertEqual(report.attempts, 2)
        self.assertFalse(report.used_fallback)
        self.assertEqual(gen.call_count, 2)
        # Verify reflection prompt contained the specific critique feedback
        reflection_prompt = gen.call_args_list[1].args[0]
        self.assertIn("automated Critic found", reflection_prompt)
        self.assertIn("QUIZ_START", reflection_prompt)
        self.assertIn("flask", output)

    def test_persistent_invalid_output_falls_back_to_offline_lesson(self):
        teacher = TeacherAgent()
        with patch.object(teacher, "generate_response", side_effect=["bad 1", "still bad 2"]) as gen:
            output, report = teacher.generate_learning_content_with_reflection(["cup"], max_retries=1)

        self.assertFalse(report.passed)
        self.assertTrue(report.used_fallback)
        self.assertEqual(report.attempts, 2)
        self.assertEqual(gen.call_count, 2)
        self.assertIn("[QUIZ_START]", output)
        self.assertEqual(critique_lesson(output, ["cup"]), [])


if __name__ == "__main__":
    unittest.main()

"""Central OrchestratorAgent coordinating Detect, Teacher, Voice, and Chat specialist agents."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import logging
from pathlib import Path
import re
from time import perf_counter
from typing import Any, Callable, Dict, List, Literal, Optional

from pydantic import BaseModel

from backend.app.services.model_manager import get_model_manager
from backend.app.utils.parsers import extract_quiz

logger = logging.getLogger("backend.app.services.agents.orchestrator")


class RouteDecision(BaseModel):
    """Structured routing decision emitted by OrchestratorAgent."""

    target_agent: Literal[
        "DetectAgent",
        "TeacherAgent",
        "VoiceAgent",
        "ChatAgent",
        "MouthAssessment",
    ]
    secondary_agents: List[str] = []
    intent: str
    reason: str


@dataclass
class AgentStepTrace:
    """Observability record for a single specialist agent handoff."""

    agent: str
    action: str
    status: Literal["ok", "fallback", "error"]
    elapsed_ms: int
    details: Dict[str, Any] = field(default_factory=dict)


@dataclass
class OrchestrationTrace:
    """End-to-end execution trace across coordinated specialist agents."""

    workflow: str
    steps: List[AgentStepTrace] = field(default_factory=list)
    total_elapsed_ms: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "workflow": self.workflow,
            "total_elapsed_ms": self.total_elapsed_ms,
            "agent_path": [step.agent for step in self.steps],
            "steps": [asdict(step) for step in self.steps],
        }


_LESSON_INTENT = re.compile(
    r"\b(?:tạo bài học|soạn bài|tạo quiz|câu hỏi trắc nghiệm|generate lesson|create quiz|flashcard)\b",
    re.IGNORECASE,
)


class OrchestratorAgent:
    """
    Supervisor agent that routes multimodal user intents, dispatches specialist agents,
    enforces bounded fallback policies, and records structured handoff traces.
    """

    def __init__(
        self,
        *,
        vision_provider: Optional[Callable[[], Any]] = None,
        teacher_provider: Optional[Callable[[], Any]] = None,
        voice_provider: Optional[Callable[[], Any]] = None,
        chat_provider: Optional[Callable[[], Any]] = None,
    ) -> None:
        self._vision_provider = vision_provider
        self._teacher_provider = teacher_provider
        self._voice_provider = voice_provider
        self._chat_provider = chat_provider

    def _get_vision(self):
        if self._vision_provider:
            return self._vision_provider()
        from backend.app.services.agents.vision import DetectAgent

        return DetectAgent()

    def _get_teacher(self):
        if self._teacher_provider:
            return self._teacher_provider()
        from backend.app.services.agents.teacher import TeacherAgent

        return TeacherAgent()

    def _get_voice(self):
        if self._voice_provider:
            return self._voice_provider()
        from backend.app.services.agents.voice import VoiceAgent

        return VoiceAgent()

    def _get_chat(self):
        if self._chat_provider:
            return self._chat_provider()
        from backend.app.services.agents.chat import ChatAgent

        return ChatAgent()

    def route_user_intent(
        self,
        message: str = "",
        *,
        has_image: bool = False,
        has_audio: bool = False,
        has_video: bool = False,
    ) -> RouteDecision:
        """Route an incoming multimodal or text request to the appropriate specialist agent(s)."""
        if has_video:
            return RouteDecision(
                target_agent="MouthAssessment",
                secondary_agents=["VoiceAgent"],
                intent="mouth_and_audio_assessment",
                reason="Video input requires parallel MediaPipe lip-tracking and VoiceAgent phoneme fusion.",
            )
        if has_image:
            return RouteDecision(
                target_agent="DetectAgent",
                secondary_agents=["TeacherAgent"],
                intent="visual_vocabulary_learning",
                reason="Image input requires DetectAgent object/scene extraction followed by TeacherAgent lesson synthesis.",
            )
        if has_audio:
            return RouteDecision(
                target_agent="VoiceAgent",
                secondary_agents=[],
                intent="pronunciation_evaluation",
                reason="Audio input routes directly to VoiceAgent CPU phoneme recognition.",
            )
        if message and _LESSON_INTENT.search(message):
            return RouteDecision(
                target_agent="TeacherAgent",
                secondary_agents=[],
                intent="lesson_generation",
                reason="Explicit lesson/quiz request routed to TeacherAgent.",
            )
        return RouteDecision(
            target_agent="ChatAgent",
            secondary_agents=[],
            intent="tutor_conversation",
            reason="Text dialogue or pronunciation lookup routed to ChatAgent.",
        )

    def run_image_learning_pipeline(
        self,
        file_path: str | Path,
        *,
        scan_mode: str = "auto",
        user_memory: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Coordinate DetectAgent -> TeacherAgent (with Self-Reflection & offline fallback)
        and return both the learning payload and a structured orchestration trace.
        """
        pipeline_start = perf_counter()
        trace = OrchestrationTrace(workflow="visual_vocabulary_learning")

        # Step 1: Vision perception via DetectAgent
        t0 = perf_counter()
        labels, annotated_path, detected_objects, scene_context = self._get_vision().detect_hybrid(
            file_path, scan_mode=scan_mode
        )
        vision_ms = round((perf_counter() - t0) * 1000)
        trace.steps.append(
            AgentStepTrace(
                agent="DetectAgent",
                action=f"detect_hybrid(scan_mode={scan_mode})",
                status="ok" if annotated_path else "error",
                elapsed_ms=vision_ms,
                details={
                    "object_count": len(detected_objects or []),
                    "unique_labels": labels,
                },
            )
        )
        if not annotated_path:
            trace.total_elapsed_ms = round((perf_counter() - pipeline_start) * 1000)
            return {
                "annotated_path": None,
                "labels": [],
                "detected_objects": [],
                "scene_context": scene_context,
                "lesson_text": "",
                "quiz_data": None,
                "orchestration": trace.to_dict(),
            }

        # Step 2: Adaptive lesson synthesis + Self-Reflection via TeacherAgent
        teacher = self._get_teacher()
        t1 = perf_counter()
        try:
            raw_response, reflection_report = teacher.generate_learning_content_with_reflection(
                labels, scene_context=scene_context, user_memory=user_memory
            )
            lesson_text, quiz_data = extract_quiz(raw_response)
            teacher_ms = round((perf_counter() - t1) * 1000)
            trace.steps.append(
                AgentStepTrace(
                    agent="TeacherAgent",
                    action="generate_learning_content_with_reflection",
                    status="fallback" if reflection_report.used_fallback else "ok",
                    elapsed_ms=teacher_ms,
                    details={
                        "reflection_passed": reflection_report.passed,
                        "attempts": reflection_report.attempts,
                        "used_fallback": reflection_report.used_fallback,
                    },
                )
            )
        except Exception as exc:
            logger.warning("Orchestrator caught TeacherAgent failure (%s); activating offline lesson.", exc)
            try:
                raw_response = teacher.build_offline_lesson(
                    labels, scene_context=scene_context, user_memory=user_memory
                )
                lesson_text, quiz_data = extract_quiz(raw_response)
            except Exception:
                lesson_text, quiz_data = "Chào mừng bạn! Hãy tiếp tục khám phá các từ vựng thú vị nhé.", None
            teacher_ms = round((perf_counter() - t1) * 1000)
            trace.steps.append(
                AgentStepTrace(
                    agent="TeacherAgent",
                    action="build_offline_lesson",
                    status="fallback",
                    elapsed_ms=teacher_ms,
                    details={"error": type(exc).__name__},
                )
            )

        trace.total_elapsed_ms = round((perf_counter() - pipeline_start) * 1000)
        return {
            "annotated_path": annotated_path,
            "labels": labels,
            "detected_objects": detected_objects,
            "scene_context": scene_context,
            "lesson_text": lesson_text,
            "quiz_data": quiz_data,
            "orchestration": trace.to_dict(),
        }

    def get_system_status(self) -> Dict[str, Any]:
        """Return registered specialist agents and currently loaded CPU models."""
        return {
            "orchestrator": "OrchestratorAgent",
            "specialists": [
                "DetectAgent",
                "TeacherAgent",
                "VoiceAgent",
                "ChatAgent",
                "MouthAssessment",
            ],
            "models": get_model_manager().get_status(),
        }

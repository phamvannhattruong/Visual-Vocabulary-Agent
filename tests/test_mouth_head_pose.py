"""Unit tests for 3D Head Pose extraction and 2-tier Head Pose Guard."""

import math
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.services.mouth_assessment.features import BLENDSHAPES, extract_head_pose
from backend.app.services.mouth_assessment.practice import assess_frames
from backend.app.services.mouth_assessment.quality import ClipQuality


def _rotation_matrix_yaw_deg(yaw_deg: float):
    rad = math.radians(yaw_deg)
    c, s = math.cos(rad), math.sin(rad)
    return [
        [c, 0.0, s, 0.0],
        [0.0, 1.0, 0.0, 0.0],
        [-s, 0.0, c, 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ]


def _rotation_matrix_pitch_deg(pitch_deg: float):
    rad = math.radians(pitch_deg)
    c, s = math.cos(rad), math.sin(rad)
    return [
        [1.0, 0.0, 0.0, 0.0],
        [0.0, c, -s, 0.0],
        [0.0, s, c, 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ]


def _tracked_row(ms: int, head_pose=None):
    metrics = {
        "eye_span_px": 100.0,
        "mouth_width_ratio": 0.5,
        "mouth_opening_ratio": 0.1,
        "mouth_aspect_ratio": 0.2,
        "blendshapes": {k: 0.1 for k in BLENDSHAPES},
    }
    if head_pose is not None:
        metrics["head_pose"] = head_pose
    return {
        "segment_id": "practice",
        "timestamp_ms": ms,
        "relative_ms": ms,
        "status": "tracked",
        "metrics": metrics,
    }


class TestMouthHeadPoseGuard(unittest.TestCase):
    def test_extract_head_pose_angles_from_3d_matrix(self):
        straight = extract_head_pose(SimpleNamespace(facial_transformation_matrixes=[_rotation_matrix_yaw_deg(0.0)]))
        self.assertEqual(straight, {"yaw_deg": 0.0, "pitch_deg": 0.0, "roll_deg": 0.0})

        turned = extract_head_pose(SimpleNamespace(facial_transformation_matrixes=[_rotation_matrix_yaw_deg(35.0)]))
        self.assertAlmostEqual(turned["yaw_deg"], 35.0, places=1)
        self.assertAlmostEqual(turned["pitch_deg"], 0.0, places=1)

        pitched = extract_head_pose(SimpleNamespace(facial_transformation_matrixes=[_rotation_matrix_pitch_deg(28.0)]))
        self.assertAlmostEqual(pitched["pitch_deg"], 28.0, places=1)

        self.assertIsNone(extract_head_pose(SimpleNamespace()))

    def test_clip_quality_two_tier_head_pose_warnings_and_legacy_compatibility(self):
        # Legacy frames without head_pose produce no head_turned warnings
        q_legacy = ClipQuality()
        for i in range(10):
            q_legacy.add(_tracked_row(i * 33, head_pose=None))
        self.assertNotIn("head_turned", q_legacy.report(350)["warnings"])

        # Moderate tilt (26 deg on >40% frames) -> warning only
        q_warn = ClipQuality()
        for i in range(10):
            pose = {"yaw_deg": 26.0, "pitch_deg": 0.0, "roll_deg": 0.0} if i < 6 else {"yaw_deg": 5.0, "pitch_deg": 0.0, "roll_deg": 0.0}
            q_warn.add(_tracked_row(i * 33, head_pose=pose))
        warn_report = q_warn.report(350)
        self.assertIn("head_turned", warn_report["warnings"])
        self.assertNotIn("head_turned_severe", warn_report["warnings"])

        # Severe tilt (36 deg on >60% frames) -> severe warning
        q_severe = ClipQuality()
        for i in range(10):
            pose = {"yaw_deg": 36.0, "pitch_deg": 0.0, "roll_deg": 0.0} if i < 8 else {"yaw_deg": 2.0, "pitch_deg": 0.0, "roll_deg": 0.0}
            q_severe.add(_tracked_row(i * 33, head_pose=pose))
        severe_report = q_severe.report(350)
        self.assertIn("head_turned_severe", severe_report["warnings"])
        self.assertIn("head_turned", severe_report["warnings"])

    def test_assess_frames_rejects_severe_head_turn_with_head_turned_reason(self):
        frames = [_tracked_row(i * 33, head_pose={"yaw_deg": 40.0, "pitch_deg": 0.0, "roll_deg": 0.0}) for i in range(10)]
        fake_sample = {"quality": {"warnings": ["head_turned_severe", "head_turned"]}}
        with patch("backend.app.services.mouth_assessment.practice.summarize_clip", return_value=fake_sample):
            result = assess_frames(frames, "iː", "src-1")
        self.assertEqual(result["status"], "insufficient_input")
        self.assertEqual(result["reasons"], ["head_turned"])


if __name__ == "__main__":
    unittest.main()


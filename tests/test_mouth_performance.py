"""Unit tests for MediaPipe FaceLandmarker pooling and SHA-256 verification cache."""

import hashlib
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import av
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.services.mouth_assessment.video import (
    DEFAULT_MODEL,
    LandmarkerPool,
    clear_model_verification_cache,
    verify_model_sha256,
)
from backend.app.services.mouth_assessment.practice import decode


def _blank_webm(num_frames: int = 4) -> bytes:
    buf = io.BytesIO()
    with av.open(buf, mode="w", format="webm") as container:
        stream = container.add_stream("libvpx", rate=10)
        stream.width = 64
        stream.height = 64
        stream.pix_fmt = "yuv420p"
        frame = av.VideoFrame.from_ndarray(np.zeros((64, 64, 3), dtype=np.uint8), format="rgb24")
        for _ in range(num_frames):
            for pkt in stream.encode(frame):
                container.mux(pkt)
        for pkt in stream.encode(None):
            container.mux(pkt)
    return buf.getvalue()


class TestMouthServerPerformance(unittest.TestCase):
    def test_verify_model_sha256_caches_unchanged_file(self):
        clear_model_verification_cache()
        with tempfile.TemporaryDirectory() as tmpdir:
            fake_model = Path(tmpdir) / "face_landmarker.task"
            payload = b"fake-model-bytes"
            fake_model.write_bytes(payload)
            expected_hash = hashlib.sha256(payload).hexdigest()

            with (
                patch("backend.app.services.mouth_assessment.video.MODEL_SHA256", expected_hash),
                patch("backend.app.services.mouth_assessment.video.hashlib.sha256", wraps=hashlib.sha256) as spy_sha,
            ):
                self.assertTrue(verify_model_sha256(fake_model))
                self.assertTrue(verify_model_sha256(fake_model))
                self.assertEqual(spy_sha.call_count, 1)

    def test_landmarker_pool_reuses_healthy_slot_and_recovers_after_error(self):
        pool = LandmarkerPool(max_size=2)
        detectors = [Mock(), Mock()]

        with (
            patch("backend.app.services.mouth_assessment.video.detector_options", return_value=Mock()),
            patch("backend.app.services.mouth_assessment.video.FaceLandmarker.create_from_options", side_effect=detectors) as create,
        ):
            with pool.acquire(DEFAULT_MODEL) as slot1:
                slot1.last_detector_ms = 2500
                first_detector = slot1.detector

            with pool.acquire(DEFAULT_MODEL) as slot2:
                self.assertIs(slot2.detector, first_detector)
                self.assertEqual(slot2.last_detector_ms, 2500)

            self.assertEqual(create.call_count, 1)

            with self.assertRaises(RuntimeError):
                with pool.acquire(DEFAULT_MODEL):
                    raise RuntimeError("boom")

            first_detector.close.assert_called_once()

            with pool.acquire(DEFAULT_MODEL) as slot3:
                self.assertIs(slot3.detector, detectors[1])
                self.assertEqual(slot3.last_detector_ms, 0)

            self.assertEqual(create.call_count, 2)
        pool.clear()

    @unittest.skipUnless(DEFAULT_MODEL.is_file(), "Face Landmarker model not installed")
    def test_consecutive_pooled_decodes_succeed_with_monotonic_clock(self):
        clip = _blank_webm(num_frames=3)
        frames1 = decode(clip)
        frames2 = decode(clip)
        self.assertEqual(len(frames1), 3)
        self.assertEqual(len(frames2), 3)


if __name__ == "__main__":
    unittest.main()


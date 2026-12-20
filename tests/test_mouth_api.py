"""HTTP contract for short video assessment."""
import io
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from backend.app.services.mouth_assessment import debug
from unittest.mock import patch
from zipfile import ZipFile

import av
import numpy as np
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.api.routes.learning import router
from backend.app.services.mouth_assessment import practice
from backend.app.services.mouth_assessment.reference import DEFAULT_ZIP
from backend.app.services.mouth_assessment.video import DEFAULT_MODEL


class MouthApiTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(router, prefix="/api/v1")
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def send(self, payload, ipa="/iː/"):
        return self.client.post("/api/v1/evaluate-mouth", data={"ipa": ipa},
                                files={"video": ("test.webm", payload, "video/webm")})

    def test_invalid_upload(self):
        self.assertEqual(self.send(b"junk", "invalid_ipa").status_code, 422)
        self.assertEqual(self.send(b"junk").status_code, 415)
        self.assertEqual(self.send(b"").status_code, 422)
        with patch.object(practice, "MAX_BYTES", 2):
            self.assertEqual(self.send(b"large").status_code, 413)

    def test_no_face_and_multiple_faces(self):
        for status in ("no_face", "multiple_faces"):
            with patch.object(practice, "decode", return_value=[dict(status=status)]):
                body = self.send(b"clip").json()
            self.assertEqual(body["status"], "insufficient_input")
            self.assertEqual(body["reasons"], [status])
            self.assertIsNone(body["predicted_ipa"])

    def test_audio_lead_does_not_count_as_tracking_loss(self):
        from types import SimpleNamespace
        from unittest.mock import MagicMock
        stream = SimpleNamespace(start_time=1921, time_base=.001, width=480, height=360)
        container = MagicMock()
        container.__enter__.return_value.streams.video = [stream]
        with patch.object(av, "open", return_value=container), \
                patch("backend.app.services.mouth_assessment.video.model_file"), \
                patch("backend.app.services.mouth_assessment.video.detector_options"), \
                patch("backend.app.services.mouth_assessment.video.segment_frames", return_value=[]) as frames:
            practice.decode(b"\x1a\x45\xdf\xa3")
        self.assertAlmostEqual(frames.call_args.args[2], 1.921)

    @unittest.skipUnless(DEFAULT_MODEL.exists(), "local face model required")
    def test_decode_blank_webm_and_mp4(self):
        for fmt, codec in (("webm", "libvpx"), ("mp4", "libx264")):
            data = io.BytesIO()
            with av.open(data, mode="w", format=fmt) as out:
                stream = out.add_stream(codec, rate=25)
                stream.width, stream.height = 160, 120
                stream.pix_fmt = "yuv420p"
                for i in range(4):
                    frame = av.VideoFrame.from_ndarray(np.zeros((120, 160, 3), dtype=np.uint8), format="rgb24")
                    frame.pts = i
                    out.mux(stream.encode(frame))
                out.mux(stream.encode())
            result = self.send(data.getvalue())
            self.assertEqual(result.status_code, 200, result.text)
            self.assertEqual(result.json()["reasons"], ["no_face"])

    def test_compare_and_rules_fallback(self):
        ref = practice.references()
        sample = ref["samples"]["iː"][0]
        frames = []
        with ZipFile(DEFAULT_ZIP) as archive, archive.open("mouth_frames.jsonl") as source:
            for frame in map(json.loads, source):
                if frame["segment_id"] == sample["segment_id"]:
                    frame.update(segment_id="practice", timestamp_ms=frame["relative_ms"])
                    frames.append(frame)
        with patch.object(practice, "decode", return_value=frames):
            response = self.send(b"clip")
            self.assertEqual(response.status_code, 200, response.text)
            result = response.json()
            self.assertEqual(result["status"], "compared")
            self.assertIsNone(result["predicted_ipa"])
            self.assertEqual(result["assessment"]["mode"], "descriptive")
            self.assertIsNone(result["assessment"]["visual_label"])
            self.assertIn("mouth_width_ratio", result["comparisons"])
            self.assertNotIn("landmarks", result)
            self.assertNotIn("score", result)
            for error in (FileNotFoundError, ValueError):
                with patch.object(practice, "feedback_rules", side_effect=error):
                    fallback = self.send(b"clip").json()
                self.assertEqual(fallback["status"], "compared")
                self.assertIn("rules_unavailable", fallback["warnings"])
                self.assertNotIn("assessment", fallback)
                self.assertEqual(result["comparisons"], fallback["comparisons"])

    def test_b_uses_same_rules_pipeline(self):
        sample = practice.references()["samples"]["b"][0]
        with ZipFile(DEFAULT_ZIP) as archive, archive.open("mouth_frames.jsonl") as source:
            frames = [dict(f, segment_id="practice", timestamp_ms=f["relative_ms"])
                      for f in map(json.loads, source) if f["segment_id"] == sample["segment_id"]]
        with patch.object(practice, "decode", return_value=frames):
            result = self.send(b"clip", "/b/").json()
        self.assertEqual(result["status"], "compared")
        self.assertEqual(result["reference_count"], 10)
        self.assertIsNone(result["predicted_ipa"])
        self.assertIn("assessment", result)
        self.assertNotIn("reference_only", result["warnings"])
        self.assertIn("closed_ms", result["comparisons"])
        self.assertIn("release", result["comparisons"])

    def test_opt_in_debug(self):
        payload = b"fake webm"
        with TemporaryDirectory() as tmp, patch.object(debug, "DEBUG_ROOT", Path(tmp)), \
                patch.object(practice, "decode", return_value=[{"status": "no_face"}]):
            self.send(payload, "b")
            self.assertEqual(list(Path(tmp).iterdir()), [])
            def save():
                return self.client.post("/api/v1/evaluate-mouth",
                                        data={"ipa": "/b/", "save_debug": "true"},
                                        files={"video": ("../other.webm", payload, "video/webm")})
            self.assertEqual(save().status_code, 403)
            with patch.object(debug, "debug_enabled", return_value=True):
                result = save().json()
                self.assertEqual(result["debug"]["status"], "saved")
                folder = Path(tmp) / result["debug"]["id"]
                self.assertEqual((folder / "b.webm").read_bytes(), payload)
                meta = json.loads((folder / "assessment.json").read_text(encoding="utf8"))
                self.assertEqual(meta["target_ipa"], "b")
                self.assertEqual(meta["assessment"]["reasons"], ["no_face"])
                with patch.object(debug, "MAX_RECORDINGS", 1):
                    self.assertEqual(save().json()["debug"]["status"], "full")
                with patch.object(debug, "save_recording", side_effect=OSError):
                    response = save().json()
                    self.assertEqual(response["debug"]["status"], "failed")
                    self.assertEqual(response["status"], "insufficient_input")

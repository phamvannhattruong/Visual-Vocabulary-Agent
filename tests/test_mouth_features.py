"""Regression checks for the mouth feature extractor."""
import csv
import io
import json
import math
import unittest
from collections import Counter
from pathlib import Path
from types import SimpleNamespace as NS
from zipfile import ZipFile

from tempfile import TemporaryDirectory
from unittest.mock import patch

from backend.app.services.mouth_assessment.features import mouth_measurements
from backend.app.services.mouth_assessment.quality import ClipQuality

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "training/data/collected/mouth_dataset"


def face():
    points = [NS(x=.5, y=.5) for _ in range(478)]
    points[33].x, points[263].x = .25, .75
    points[61].x, points[291].x = .375, .625
    points[13].y, points[14].y = .4, .6
    return NS(face_landmarks=[points], face_blendshapes=[
        [NS(category_name="jawOpen", score=.12345678)]
    ])


class Geometry(unittest.TestCase):
    def test_reference(self):
        result = face()
        row = mouth_measurements(result, 800, 400)
        self.assertEqual(row["metrics"], {
            "eye_span_px": 400, "mouth_width_ratio": .5, "mouth_opening_ratio": .2,
            "mouth_aspect_ratio": .4, "blendshapes": {"jawOpen": .123457},
        })
        self.assertEqual(list(map(int, row["landmarks"])), [
            61, 185, 40, 39, 37, 0, 267, 269, 270, 409, 291, 375, 321, 405, 314, 17, 84, 181, 91, 146,
            78, 191, 80, 81, 82, 13, 312, 311, 310, 415, 308, 324, 318, 402, 317, 14, 87, 178, 88, 95,
        ])
        for point in result.face_landmarks[0]:
            point.x += .1
            point.y -= .1
        scaled = mouth_measurements(result, 1600, 800)
        self.assertEqual(scaled["metrics"], dict(row["metrics"], eye_span_px=800))


class DatasetRegression(unittest.TestCase):
    def test_archive(self):
        counts = Counter()
        with ZipFile(DATA / "mouth_dataset.zip") as archive:
            rows = list(csv.DictReader(io.TextIOWrapper(archive.open("segments.csv"), encoding="utf-8-sig")))
            self.assertEqual(len(rows), 436)
            with archive.open("mouth_frames.jsonl") as frames:
                for line in frames:
                    frame = json.loads(line)
                    counts[frame["status"]] += 1
                    if frame["status"] != "tracked":
                        continue
                    points, metrics = frame["landmarks"], frame["metrics"]
                    self.assertEqual(len(points), 40)
                    self.assertEqual(len(metrics["blendshapes"]), 6)
                    for a, b, key in (("61", "291", "mouth_width_ratio"),
                                      ("13", "14", "mouth_opening_ratio")):
                        dx = (points[a][0] - points[b][0]) * frame["width"]
                        dy = (points[a][1] - points[b][1]) * frame["height"]
                        self.assertAlmostEqual(math.hypot(dx, dy) / metrics["eye_span_px"],
                                               metrics[key], delta=.00003)
                    self.assertAlmostEqual(metrics["mouth_opening_ratio"] / metrics["mouth_width_ratio"],
                                           metrics["mouth_aspect_ratio"], delta=.00001)
        self.assertEqual(counts, {"tracked": 22178, "multiple_faces": 514})


class EdgeCases(unittest.TestCase):
    def test_faces_and_invalid_geometry(self):
        for faces, status in (([], "no_face"), ([[], []], "multiple_faces"), ([[]], "invalid_landmarks")):
            self.assertEqual(mouth_measurements(NS(face_landmarks=faces), 100, 200),
                             dict(status=status, landmarks=None, metrics=None))
        for index, value in ((33, .75), (61, .625), (40, math.nan), (14, math.inf)):
            result = face()
            result.face_landmarks[0][index].x = value
            self.assertEqual(mouth_measurements(result, 100, 200)["status"], "invalid_landmarks")

    def test_closed_lips_and_partial_blendshapes(self):
        result = face()
        result.face_landmarks[0][13].y = .6
        row = mouth_measurements(result, 100, 200)
        self.assertEqual(row["metrics"]["mouth_aspect_ratio"], 0)
        quality = ClipQuality()
        for t, status in [(0, "no_face"), (31, "multiple_faces"), (80, "tracked"), (90, "corrupt_frame")]:
            quality.add(dict(row, relative_ms=t, status=status))
        report = quality.report(110)
        self.assertEqual(report["tracking_ratio"], .25)
        self.assertEqual(report["longest_tracking_gap_ms"], 80)
        self.assertEqual(report["frames_missing_blendshapes"], 1)
        self.assertEqual(len(report["missing_counts"]), 5)
        self.assertNotIn("jawOpen", report["missing_counts"])
        self.assertIn("low_tracking_coverage", report["warnings"])

    def test_threshold_and_trailing_gap(self):
        quality = ClipQuality()
        for i in range(9):
            quality.add(dict(mouth_measurements(face(), 100, 100), relative_ms=i * 30))
        quality.add(dict(status="no_face", relative_ms=270))
        report = quality.report(305)
        self.assertEqual(report["longest_tracking_gap_ms"], 35)
        self.assertNotIn("low_tracking_coverage", report["warnings"])


class VideoTests(unittest.TestCase):
    def test_rotation_and_detector_clock(self):
        import numpy as np
        from backend.app.services.mouth_assessment import video

        frames = [NS(time=t, width=80, height=40, rotation=90, is_corrupt=False,
                     to_ndarray=lambda format: np.zeros((40, 80, 3), dtype=np.uint8))
                  for t in (1, 1.0002, 1.033, 1.045, 1.05)]
        frames[3].is_corrupt = True
        times = []

        def detect(image, timestamp):
            self.assertEqual((image.width, image.height), (40, 80))
            times.append(timestamp)
            return face()

        with patch.object(video.FaceLandmarker, "create_from_options") as create:
            detector = create.return_value.__enter__.return_value
            detector.detect_for_video.side_effect = detect
            rows = list(video.segment_frames(NS(decode=lambda stream: frames), None, 0, "s",
                                             None, 1000, 1050, seek=False))
            create.return_value.__exit__.assert_called_once()
        self.assertEqual(times, [0, 1, 33])
        self.assertEqual([r["relative_ms"] for r in rows], [0, .2, 33, 45])
        self.assertEqual(rows[-1]["status"], "corrupt_frame")

    def test_invalid_video_and_model(self):
        from backend.app.services.mouth_assessment.video import extract_frames, detector_options
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "invalid.mp4"
            with self.assertRaisesRegex(ValueError, "Missing"):
                detector_options(path)
            path.write_bytes(b"invalid")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                detector_options(path)
            with patch("backend.app.services.mouth_assessment.video.detector_options"):
                with self.assertRaisesRegex(ValueError, "decode"):
                    list(extract_frames(path, "s"))

    @unittest.skipUnless((DATA / "face_landmarker.task").exists(), "local model not installed")
    def test_video_export(self):
        import av
        import numpy as np
        from training.scripts.extract_mouth_features import export
        from training.scripts.analyze_mouth_dataset import analyze

        with TemporaryDirectory() as tmp:
            for ext, codec in (("mp4", "libx264"), ("webm", "libvpx")):
                path = Path(tmp) / ("clip." + ext)
                output = Path(tmp) / ext
                with av.open(str(path), "w") as container:
                    stream = container.add_stream(codec, rate=25)
                    stream.width, stream.height = 160, 240
                    stream.pix_fmt = "yuv420p"
                    for i in range(4):
                        frame = av.VideoFrame.from_ndarray(np.zeros((240, 160, 3), dtype=np.uint8), format="rgb24")
                        frame.pts = i
                        container.mux(stream.encode(frame))
                    container.mux(stream.encode())
                report = export(path, output, ipa="p")
                self.assertEqual(report["statuses"], {"no_face": 4})
                self.assertEqual(analyze(output)[0]["frames"], 4)
                with self.assertRaises(FileExistsError):
                    export(path, output)
                with self.assertRaisesRegex(ValueError, "No video frames"):
                    export(path, output / "empty", start_ms=1000)
                self.assertFalse((output / "empty").exists())

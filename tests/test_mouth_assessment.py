"""Regression checks for unsupervised, isolated mouth comparisons."""
import copy
import csv
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from backend.app.services.mouth_assessment.evaluator import compare_sample, evaluate
from backend.app.services.mouth_assessment.matching import align, compare, normalize, shape_error, summary
from backend.app.services.mouth_assessment.reference import (
    DEFAULT_ZIP, PRACTICE_TARGETS, TARGETS, InsufficientInput, build, save_json, summarize_clip,
)
from backend.app.services.mouth_assessment.sounds import Motion, PRACTICE, needs_contact
from backend.app.services.mouth_assessment.temporal import (
    bilabial_movement, dtw, inner_gap, movement, resample,
)


class MatchingTests(unittest.TestCase):
    def test_motion_rules_are_independent_of_classifier_labels(self):
        self.assertTrue(set(TARGETS).issubset(PRACTICE_TARGETS))
        self.assertNotIn("b", TARGETS)
        self.assertEqual(PRACTICE["b"], Motion.CLOSE_RELEASE)
        self.assertEqual(PRACTICE["m"], Motion.HOLD_CLOSED)
        self.assertFalse(needs_contact("uː"))
        self.assertFalse(needs_contact("unknown"))

    def test_stop_after_leading_rest(self):
        opening = [.005] * 6 + [.07] * 3 + [.005] * 3 + [.12] * 3
        for target in ("p", "b"):
            _, windows = bilabial_movement(np.arange(15) * 32, opening, opening,
                                           [.55] * 15, 480, target)
            self.assertEqual(windows["closed_ms"], [288, 384])

    def test_contact_perpendicular_to_tilted_lips(self):
        points = {"61": np.array([0, 0]), "291": np.array([50, 50])}
        for a, b in (("82", "87"), ("13", "14"), ("312", "317")):
            points[a] = np.array([10, 10])
            points[b] = np.array([14, 14])
        points["14"] = np.array([10, 20])
        self.assertAlmostEqual(inner_gap(points, 100), 0)

    def test_closure_noise_and_release_before_rest(self):
        opening = np.array([.2, .04, .04, .055, .04, .04, .2, .2] + [.01]*8)
        t = np.arange(len(opening)) * 40
        for target in ("b", "p", "m"):
            values, windows = bilabial_movement(t, opening, opening, np.full(len(t), .55), 640, target)
            if target == "m":
                self.assertEqual(values["closed_ms"], 320)
            else:
                self.assertEqual(windows["closed_ms"], [40, 240])
                self.assertAlmostEqual(values["release"], .16)

    def test_isolated_dip_and_continuously_open_lips(self):
        for opening in ([.2, .01, .21, .2], [.07, .07, .07, .07], [.2, .09, .09, .20]):
            values, _ = bilabial_movement([0, 40, 80, 120], opening, opening, [.6]*4, 160, "p")
            self.assertEqual(values["closed_ms"], 0)

    def test_mad_and_direction(self):
        stats = summary([.2] * 5)
        self.assertIsNone(compare(.3, stats)["mad_units"])
        self.assertEqual([compare(x, stats)["direction"] for x in (.1, .2, .3)],
                         ["below", "within", "above"])

    def test_proper_rotation(self):
        points = np.random.default_rng(11).normal(size=(40, 2))
        a = normalize(points)
        b = normalize(5 * points @ [[0, 1], [-1, 0]] + [31, -4])
        np.testing.assert_allclose(align(a, b), b, atol=1e-12)
        self.assertGreater(sum(shape_error(a, a * [-1, 1])), .1)
        with self.assertRaisesRegex(ValueError, "degenerate"):
            normalize(np.zeros((40, 2)))

    def test_temporal_order(self):
        t = np.arange(10) * 40
        hold = np.array([.2, .1] + [.01]*8)
        burst = np.array([.2, .1, .01, .01, .01, .25, .24, .22, .18, .17])
        self.assertEqual(movement(t, hold, 400)[0]["closed_ms"], 320)
        self.assertEqual(movement(t, hold, 400)[0]["release"], 0)
        self.assertAlmostEqual(movement(t, burst, 400)[0]["release"], .24)
        x = resample(np.column_stack((t, hold, burst)))
        y = resample(np.column_stack((2*t, hold, burst)))
        self.assertAlmostEqual(dtw(x, y), 0)
        self.assertGreater(dtw(x, x[::-1]), .01)


class EndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ref = build()
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.folder = Path(cls.temp.name)
        cls.path = cls.folder / "reference.json"
        save_json(cls.path, cls.ref)
        sample = cls.ref["samples"]["iː"][0]
        from zipfile import ZipFile
        with ZipFile(DEFAULT_ZIP) as archive:
            with archive.open("mouth_frames.jsonl") as stream:
                cls.frames = [f for f in map(json.loads, stream) if f["segment_id"] == sample["segment_id"]]
        cls.meta = {k: sample[k] for k in ("source_id", "start_ms", "end_ms")}
        cls.meta.update(segment_id="recording", ipa="iː", frame_count=len(cls.frames),
                        tracked_frames=len(cls.frames))
        for f in cls.frames:
            f["segment_id"] = "recording"
        with (cls.folder / "segments.csv").open("w", newline="", encoding="utf-8") as dest:
            writer = csv.DictWriter(dest, fieldnames=cls.meta.keys())
            writer.writeheader()
            writer.writerow(cls.meta)
        save_json(cls.folder / "quality_report.json", dict(cls.meta, schema_version=1, **{
            k: sample["quality"][k] for k in ("statuses", "tracking_ratio", "frames_missing_blendshapes",
                                             "missing_counts")
        }))
        (cls.folder / "mouth_frames.jsonl").write_text("\n".join(map(json.dumps, cls.frames)))

    def test_build_and_exclusion(self):
        self.assertEqual([len(self.ref["samples"][k]) for k in TARGETS], [10, 10, 9, 10, 10, 9])
        result = evaluate(self.folder, "/iː/", self.path)
        self.assertEqual(result["status"], "compared", result)
        self.assertEqual(result["reference_count"], 9)
        self.assertEqual(result["excluded_count"], 1)
        self.assertNotIn("score", result)
        self.assertIn("dtw", result["comparisons"])
        self.assertEqual(evaluate(self.folder, "m", self.path)["status"], "invalid_input")

    def test_irregular_camera_cadence_during_clear_closure(self):
        for ipa in ("p", "m"):
            sample = copy.deepcopy(self.ref["samples"][ipa][0])
            start, end = sample["windows"]["closed_ms"]
            seq = sample["sequence"]
            first = next(i for i, row in enumerate(seq) if row[0] >= start)
            self.assertLess(seq[first + 3][0], end)
            # An 80 ms gap between two closed frames, followed by regular frames.
            for row in seq[first + 1:]:
                row[0] += 47
            sample["end_ms"] += 47
            sample["windows"]["closed_ms"][1] += 47
            result = compare_sample(sample, ipa, self.ref)
            self.assertEqual(result["status"], "compared")
            self.assertNotIn("closure_not_observed", result["reasons"])
            # Two isolated observations across that same gap are insufficient.
            sample["windows"]["closed_ms"][1] = seq[first + 2][0]
            with self.assertRaisesRegex(InsufficientInput, "gap_near_closure"):
                compare_sample(sample, ipa, self.ref)

    def test_unsupported_and_missing_features(self):
        frames = copy.deepcopy(self.frames)
        for frame in frames:
            frame["metrics"]["blendshapes"] = {}
        sample = summarize_clip(self.meta, frames)
        self.assertEqual(compare_sample(sample, "invalid_ipa", self.ref)["status"], "unsupported_target")
        result = compare_sample(sample, "iː", self.ref)
        self.assertIn("unavailable:jawOpen", result["warnings"])
        self.assertNotIn("jawOpen", result["comparisons"])

    def test_bad_timestamps_and_invalid_landmarks(self):
        frames = copy.deepcopy(self.frames)
        frames[1]["relative_ms"] = 0
        with self.assertRaisesRegex(ValueError, "timestamp"):
            summarize_clip(self.meta, frames)
        frames[1] = copy.deepcopy(self.frames[1])
        frames[1]["landmarks"]["61"][0] = float("nan")
        with self.assertRaisesRegex(ValueError, "landmarks"):
            summarize_clip(self.meta, frames)

    def test_tracking_loss(self):
        for count, reason in [(3, "tracking_gap"), (6, "low_tracking_coverage")]:
            frames = copy.deepcopy(self.frames)
            for frame in frames[10:10+count]:
                frame.update(status="no_face", metrics=None, landmarks=None)
            with self.assertRaisesRegex(InsufficientInput, reason):
                summarize_clip(dict(self.meta, tracked_frames=len(frames)-count), frames)

    def test_slow_camera_skip_vs_tracking_loss(self):
        slow = self.frames[::2]
        def process(frames):
            meta = dict(self.meta, frame_count=len(frames),
                        tracked_frames=sum(f["status"] == "tracked" for f in frames))
            return summarize_clip(meta, frames)
        # One skipped capture at 15 fps makes a 133 ms interval.
        sample = process(slow[:6] + slow[7:])
        self.assertGreater(sample["quality"]["max_capture_interval_ms"], 133)
        with self.assertRaisesRegex(InsufficientInput, "tracking_gap"):
            process(slow[:6] + slow[8:])
        # An actual no-face frame in the same interval is not camera jitter.
        missing = copy.deepcopy(slow)
        missing[6].update(status="no_face", metrics=None, landmarks=None)
        with self.assertRaisesRegex(InsufficientInput, "tracking_gap"):
            process(missing)

    def test_no_motion_and_held_closure(self):
        frames = copy.deepcopy(self.frames)
        for frame in frames:
            frame["metrics"].update(mouth_width_ratio=.5, mouth_opening_ratio=.25)
        with self.assertRaisesRegex(InsufficientInput, "no_visible_motion"):
            summarize_clip(self.meta, frames)
        for frame in frames:
            frame["metrics"]["mouth_opening_ratio"] = .005
        result = compare_sample(summarize_clip(self.meta, frames), "m", self.ref)
        self.assertIn("sustained_closure_audio_required", result["warnings"])

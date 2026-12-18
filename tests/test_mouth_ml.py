"""Offline training tests use system Python. Inference checks only require NumPy."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from backend.app.services.mouth_assessment.ml_features import (
    FEATURE_SETS, VERSION, overlaps, predict_rows, vector,
)
from backend.app.services.mouth_assessment.reference import CONFIG, TARGETS
from training.scripts.predict_mouth_pattern import predict


def clip(start=0, end=1000):
    return dict(segment_id="x", source_id="src", start_ms=start, end_ms=end,
                sequence=[[i * 50, .7, .01 if i in (5, 6, 7) else .21] for i in range(20)],
                values={"jawOpen": .3}, quality={"warnings": ["missing_blendshapes"]})


def example_model():
    return dict(version=VERSION, task="visual_pattern", algorithm="linear_svm",
                variant="static", features=FEATURE_SETS["static"], classes=sorted(TARGETS),
                config=CONFIG, impute=[0, 0], mean=[0, 0], scale=[1, 1],
                coef=[[0, 0]] * 6, bias=list(range(6)), training_intervals=[clip()])


class VisualFeatures(unittest.TestCase):
    def test_no_label_or_timing_leakage(self):
        original = clip()
        shifted = dict(original, segment_id="y", target_ipa="p", ipa="m",
                       source_id="elsewhere", start_ms=5000, end_ms=6000)
        np.testing.assert_equal(vector(original), vector(shifted))
        np.testing.assert_allclose(vector(original, "geometry"), [.7, .21, .2, .15, .2])
        self.assertTrue(np.isnan(vector(original)[-1]))

    def test_overlap(self):
        self.assertTrue(overlaps(clip(), clip(999, 1200)))
        self.assertFalse(overlaps(clip(), clip(1000, 1200)))
        self.assertFalse(overlaps(clip(), dict(clip(), source_id="other")))

    def test_invalid_data(self):
        bad = clip()
        bad["sequence"][4][0] = 50
        with self.assertRaises(ValueError):
            vector(bad)
        for invalid in (dict(version=-1), dict(scale=[0, 0]), dict(features=["bad"])):
            with self.assertRaises(ValueError):
                predict_rows(dict(example_model(), **invalid), [[.1, .2]])

    def test_unlabeled_and_overlap_warning(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "model.json"
            self.assertEqual(predict(Path(tmp), path)["status"], "model_unavailable")
            path.write_text(json.dumps(example_model()))
            with patch("training.scripts.predict_mouth_pattern.read_clip", return_value=("", {}, {}, [])), \
                    patch("training.scripts.predict_mouth_pattern.summarize_clip", return_value=clip()):
                result = predict(Path(tmp), path)
            self.assertIsNone(result["target_ipa"])
            self.assertIn("training_interval_overlap", result["warnings"])
            self.assertNotIn("score", result)


@unittest.skipUnless(importlib.util.find_spec("sklearn"), "optional training dependencies")
class Training(unittest.TestCase):
    def test_folds_and_ties(self):
        from training.scripts.benchmark_mouth_ml import fold_indices, nearest, metrics
        samples = [clip(), clip(80, 900), clip(990, 1500), clip(1000, 2000)]
        self.assertEqual(fold_indices(samples, 0), [3])
        self.assertIsNone(nearest({"p": .25, "m": .25}))
        self.assertEqual(metrics(["p", "m"], [None, "m"])["correct"], 1)

    def test_saved_models_and_imputation(self):
        from training.scripts.train_mouth_model import ALGORITHMS, export_model, pipeline
        rng = np.random.default_rng(7)
        labels = np.repeat(TARGETS, 4)
        x = rng.normal(size=(len(labels), len(FEATURE_SETS["full"])))
        x[0, -1] = np.nan
        meta = dict(reference_sha256="ref", archive_sha256="archive")
        for algo in ALGORITHMS:
            fit = pipeline(algo).fit(x[1:], labels[1:])
            packed = export_model(fit, algo, "full", meta, [clip()])
            self.assertEqual(packed["impute"][-1], np.median(x[1:, -1]))
            restored = json.loads(json.dumps(packed))
            np.testing.assert_array_equal(predict_rows(restored, x), fit.predict(x))

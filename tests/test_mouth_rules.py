"""Regression checks for the descriptive practice policy."""
import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.app.services.mouth_assessment.evaluator import compare_sample
from backend.app.services.mouth_assessment.matching import OPEN, WIDTH, compare, summary
from backend.app.services.mouth_assessment.reference import PRACTICE_TARGETS, build
from backend.app.services.mouth_assessment.rules import compile_rules, describe, load_rules
from training.scripts.build_mouth_rules import export


class MouthRulesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ref = build(targets=PRACTICE_TARGETS)
        cls.rules = load_rules(cls.ref)

    def test_reproducible_export_and_reject_stale_policy(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "rules.json"
            export(self.ref, path)
            raw = path.read_bytes()
            export(self.ref, path)
            self.assertEqual(raw, path.read_bytes())
            self.assertEqual(load_rules(self.ref, path), self.rules)
            for field in ("version", "archive_sha256", "expected_model_sha256", "targets"):
                path.write_text(json.dumps({**self.rules, field: None}), encoding="utf-8")
                with self.assertRaises(ValueError):
                    load_rules(self.ref, path)
            with self.assertRaises(FileExistsError):
                export(self.ref, path)
        with self.assertRaises(ValueError):
            compile_rules({**self.ref, "profiles": {}})

    def test_all_targets_with_source_exclusion(self):
        for ipa in PRACTICE_TARGETS:
            with self.subTest(ipa=ipa):
                result = compare_sample(self.ref["samples"][ipa][0], ipa, self.ref)
                self.assertEqual(result["excluded_count"], 1)
                original = deepcopy(result)
                response = describe(ipa, result, self.rules)
                self.assertEqual(result, original)
                self.assertIsNone(response["visual_label"])
                self.assertEqual(response["mode"], "descriptive")
                self.assertTrue(set(response["evidence"]) <= result["comparisons"].keys())

    def cue(self, ipa, reasons=(), warnings=(), **directions):
        items = {k: {"direction": "within"} for k in self.rules["targets"][ipa]["required"]}
        items.update({k: {"direction": d} for k, d in directions.items()})
        result = dict(comparisons=items, reasons=reasons, warnings=warnings)
        return describe(ipa, result, self.rules)["feedback_code"]

    def test_direction_and_missing_blendshape(self):
        self.assertEqual(self.cue("iː", **{WIDTH: "below"}), "spread")
        self.assertEqual(self.cue("uː"), "review")
        self.assertEqual(self.cue("uː", mouthPucker="below"), "round")
        self.assertEqual(self.cue("ɑː", **{OPEN: "below"}), "open")
        self.assertEqual(self.cue("ɔː", mouthPucker="below"), "round")
        self.assertEqual(self.cue("iː", warnings=["conflicting_stretch_directions"],
                                  mouthPucker="above"), "review")
        stats = summary([1, 1, 1])
        self.assertEqual(compare(1, stats)["direction"], "within")
        self.assertIsNone(compare(1, stats)["mad_units"])

    def test_contact_and_distance_priority(self):
        for ipa in ("p", "b"):
            self.assertEqual(self.cue(ipa, ["closure_not_observed"]), "record_closure")
            self.assertEqual(self.cue(ipa, ["release_not_observed"], dtw="above"), "record_full_release")
            self.assertEqual(self.cue(ipa, dtw="above"), "review_motion")
            self.assertEqual(self.cue(ipa), "released")
        self.assertEqual(self.cue("m", closed_ms="below"), "hold")
        self.assertEqual(self.cue("m", warnings=["sustained_closure_audio_required"]), "sustained")
        self.assertEqual(self.cue("m"), "closed")
        self.assertEqual(self.cue("uː", dtw="above"), "review")
        self.assertEqual(self.cue("uː", outer_rms="above"), "review_shape")

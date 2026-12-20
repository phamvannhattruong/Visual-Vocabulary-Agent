"""Descriptive feedback for a requested IPA. No correctness labels or IPA prediction."""
import json
from pathlib import Path

from .features import MODEL_SHA256
from .matching import OPEN, WIDTH
from .reference import CONFIG, MIN_SAMPLES
from .sounds import Motion, PRACTICE

RULES_PATH = Path(__file__).resolve().parents[3] / "resources/mouth/mouth_rules.json"
# Ordered observations. Percentile boundaries come from compare_sample for the
# actual pool (including any source exclusions), never from a second fit.
CUES = {
    # Spread / unrounded front vowels
    "iː": [(WIDTH, "below", "spread"), ("mouthPucker", "above", "relax")],
    "ɪ": [(WIDTH, "below", "spread"), ("mouthPucker", "above", "relax")],
    "e": [(WIDTH, "below", "spread"), ("mouthPucker", "above", "relax")],
    "eɪ": [(WIDTH, "below", "spread")],
    # Rounded vowels & rounded consonants
    "uː": [("mouthPucker", "below", "round")],
    "ʊ": [("mouthPucker", "below", "round")],
    "w": [("mouthPucker", "below", "round")],
    "ʃ": [("mouthPucker", "below", "round")],
    "ʒ": [("mouthPucker", "below", "round")],
    "tʃ": [("mouthPucker", "below", "round")],
    "dʒ": [("mouthPucker", "below", "round")],
    # Open jaw vowels & diphthongs
    "ɑː": [(OPEN, "below", "open")],
    "æ": [(OPEN, "below", "open")],
    "ʌ": [(OPEN, "below", "open")],
    "aɪ": [(OPEN, "below", "open")],
    "aʊ": [(OPEN, "below", "open")],
    # Open + rounded vowels & diphthongs
    "ɔː": [("mouthPucker", "below", "round"), (OPEN, "below", "open")],
    "ɒ": [("mouthPucker", "below", "round"), (OPEN, "below", "open")],
    "ɔɪ": [("mouthPucker", "below", "round"), (OPEN, "below", "open")],
    "əʊ": [("mouthPucker", "below", "round")],
    "ʊə": [("mouthPucker", "below", "round")],
    # Bilabial nasal hold
    "m": [("closed_ms", "below", "hold")],
}


def compile_rules(reference):
    if reference["reference_version"] != 2 or reference["config"] != CONFIG:
        raise ValueError("Incompatible feature configuration")
    if reference.get("model_sha256") not in (None, MODEL_SHA256):
        raise ValueError("Unexpected face landmarker")
    targets = {}
    for ipa, motion in PRACTICE.items():
        profile = reference["profiles"].get(ipa)
        required = [WIDTH, OPEN, "outer_rms", "inner_rms", "dtw"]
        if motion != Motion.OPEN:
            required.append("closed_ms")
        if motion == Motion.CLOSE_RELEASE:
            required.append("release")
        if (not profile or profile["count"] < MIN_SAMPLES
                or not set(required).issubset(profile["stats"])):
            raise ValueError(f"Insufficient reference for /{ipa}/")
        cues = [dict(metric=k, direction=d, feedback=code) for k, d, code in CUES.get(ipa, ())]
        targets[ipa] = dict(mode="descriptive", motion=motion.value, count=profile["count"],
                            required=required, optional=[c["metric"] for c in cues if c["metric"] not in required],
                            cues=cues)
    return dict(version="1.0", reference_version=2, config=CONFIG.copy(),
                archive_sha256=reference["archive_sha256"], expected_model_sha256=MODEL_SHA256,
                reference_model_sha256=reference.get("model_sha256"), speakers=reference["speakers"],
                targets=targets)


def load_rules(reference, path=RULES_PATH):
    # Only run the reviewed policy for this archive. Editing mode in JSON
    # must never enable an unvalidated verdict.
    rules = json.loads(path.read_text(encoding="utf-8"))
    if rules != compile_rules(reference):
        raise ValueError("Stale or incompatible mouth rules")
    return rules


def describe(target, comparison, rules):
    policy = rules["targets"][target]
    items = comparison["comparisons"]
    motion = policy["motion"]
    reasons = comparison["reasons"]
    warnings = comparison["warnings"]

    def response(code, *keys):
        return dict(rules_version=rules["version"], mode=policy["mode"], visual_label=None,
                    feedback_code=code, evidence=[key for key in keys if key in items])

    if "closure_not_observed" in reasons:
        return response("record_closure")
    if "release_not_observed" in reasons:
        return response("record_full_release", "closed_ms", "release")
    if any(key not in items for key in policy["required"]):
        return response("review")
    if "sustained_closure_audio_required" in warnings:
        return response("sustained", "closed_ms")
    if "conflicting_stretch_directions" in warnings and target == "iː":
        return response("review", "mouthStretchLeft", "mouthStretchRight")

    for cue in policy["cues"]:
        key = cue["metric"]
        if key in items and items[key]["direction"] == cue["direction"]:
            return response(cue["feedback"], key)
    if motion != Motion.OPEN.value and items["dtw"]["direction"] == "above":
        return response("review_motion", "dtw", "closed_ms")
    shape = [k for k in ("outer_rms", "inner_rms") if items[k]["direction"] == "above"]
    if shape:
        return response("review_shape", *shape)
    if motion == Motion.CLOSE_RELEASE.value:
        return response("released", "closed_ms", "release")
    if motion == Motion.HOLD_CLOSED.value:
        return response("closed", "closed_ms")
    return response("review", WIDTH, OPEN)

"""Compare one isolated recording. No acoustic verdicts or correctness scores."""
import csv
import math
import json
from pathlib import Path

from .features import BLENDSHAPES, MODEL_SHA256
from .matching import DISTANCES, OPEN, WIDTH, compare, distances, fit, pair_metrics
from .reference import (CONFIG, DEFAULT_REFERENCE, MIN_SAMPLES, PRACTICE_TARGETS, InsufficientInput,
                        identity, label, summarize_clip)
from .sounds import Motion, PRACTICE, needs_contact
from .temporal import CLOSED, timing_limits


def finite_float(raw):
    value = float(raw)
    if not math.isfinite(value):
        raise ValueError("Non-finite JSON number")
    return value


def read_json(text):
    return json.loads(text, parse_constant=finite_float, parse_float=finite_float)


def read_clip(folder, target, *, require_label=True):
    with (folder / "segments.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if len(rows) != 1:
        raise ValueError("Expected exactly one segment in segments.csv")
    meta = rows[0]
    report = read_json((folder / "quality_report.json").read_text(encoding="utf-8"))
    if report["schema_version"] != 1:
        raise ValueError("Unsupported quality_report schema_version")
    if report.get("model_sha256") not in (None, MODEL_SHA256):
        raise ValueError("model_sha256 mismatch")
    if identity(report) != identity(meta) or report["segment_id"] != meta["segment_id"]:
        raise ValueError("quality_report segment_id, source_id or time mismatch")
    labels = {label(x) for x in (meta["ipa"], report["ipa"], target) if x}
    if not labels and not require_label:
        labels.add("")
    if len(labels) != 1 or (require_label and not next(iter(labels))):
        raise ValueError("Missing or conflicting IPA label")
    with (folder / "mouth_frames.jsonl").open(encoding="utf-8") as f:
        frames = [read_json(line) for line in f]
    return labels.pop(), meta, report, frames


def compare_sample(sample, target, reference):
    pool = reference["samples"].get(target, [])
    # Re-exporting a training interval may change its segment_id.
    training = [row for row in pool if identity(row) != identity(sample)]
    if target not in PRACTICE_TARGETS or len(training) < MIN_SAMPLES:
        return dict(status="unsupported_target", reasons=["insufficient_reference"])
    excluded = len(pool) - len(training)
    profile = fit(training) if excluded else reference["profiles"][target]
    if profile["count"] != len(training):
        raise ValueError("Invalid reference count")
    seq = sample["sequence"]
    if PRACTICE[target] is Motion.OPEN and all(row[2] <= CLOSED for row in seq):
        raise InsufficientInput("no_visible_opening")
    bilabial = needs_contact(target)
    if bilabial:
        # A delayed webcam frame elsewhere must not veto a well-observed closure.
        # summarize_clip already rejects gaps over MAX_GAP_MS for the full clip.
        limit = sample["quality"].get("contact_interval_limit_ms")
        if limit is None:  # Also accept references built before cadence metadata.
            _, limit = timing_limits([row[0] for row in seq])
        window = sample["windows"].get("closed_ms")
        if window:
            start, end = window
            if not any(start <= a[0] < b[0] < end and b[0] - a[0] <= limit
                       for a, b in zip(seq, seq[1:])):
                raise InsufficientInput("gap_near_closure")
        elif any(b[0] - a[0] > limit and min(a[2], b[2]) <= CLOSED
                 for a, b in zip(seq, seq[1:])):
            raise InsufficientInput("gap_near_closure")
    values = dict(sample["values"])
    values.update(distances(sample, training, pair_metrics, profile["medoid"]))
    duration = sample["end_ms"] - sample["start_ms"]
    comparisons = {}
    reasons = []
    warnings = list(sample["quality"]["warnings"])
    if excluded:
        warnings.append("matching_source_interval_excluded")
    if "model_sha256" not in reference or reference["model_sha256"] is None:
        warnings.append("reference_model_unverified")
    for key in (WIDTH, OPEN, "mouth_aspect_ratio", *BLENDSHAPES, "outer_rms", "inner_rms",
                "dtw", "closed_ms", "release"):
        if key in ("closed_ms", "release") and (not bilabial or not values["closed_ms"]):
            continue
        if key not in values or key not in profile["stats"]:
            if key in BLENDSHAPES:
                warnings.append("unavailable:" + key)
                continue
            raise ValueError(f"Missing required feature: {key}")
        stats = profile["stats"][key]
        result = compare(values[key], stats)
        window = [duration * .25, duration * .75]
        if key in ("dtw", "closed_ms", "release"):
            window = sample["windows"].get(key, [0, duration])
        unit = "eye_span"
        if key in BLENDSHAPES:
            unit = "blendshape"
        elif key in ("outer_rms", "inner_rms"):
            unit = "normalized_rms"
        elif key == "mouth_aspect_ratio":
            unit = "ratio"
        elif key == "closed_ms":
            unit = "ms"
        comparisons[key] = dict(result, unit=unit, relative_ms=window)
        if key == "release" and PRACTICE[target] is Motion.HOLD_CLOSED:
            comparisons[key]["diagnostic_only"] = True
        elif key in DISTANCES:
            if key == "dtw" and not bilabial:
                comparisons[key]["diagnostic_only"] = True
            elif result["direction"] == "above":
                reasons.append(key + "_above_reference")
        elif key in (WIDTH, OPEN, "closed_ms", "release") and result["direction"] != "within":
            reasons.append(key + "_" + result["direction"])
    if bilabial and not values["closed_ms"]:
        reasons.append("closure_not_observed")
    if PRACTICE[target] is Motion.CLOSE_RELEASE and values["closed_ms"] and not values["release"]:
        reasons.append("release_not_observed")
    if PRACTICE[target] is Motion.HOLD_CLOSED and values["closed_ms"] > .95 * duration:
        warnings.append("sustained_closure_audio_required")
    if ("mouthStretchLeft" in comparisons and "mouthStretchRight" in comparisons
            and {comparisons[k]["direction"] for k in ("mouthStretchLeft", "mouthStretchRight")}
            == {"above", "below"}):
        warnings.append("conflicting_stretch_directions")
    return dict(status="compared", reasons=reasons, warnings=warnings, comparisons=comparisons,
                reference_count=len(training), excluded_count=excluded)


def evaluate(folder, target="", reference_path=DEFAULT_REFERENCE):
    result = dict(schema_version=1, reference_version=2, experimental=True, segment_id=None,
                  target_ipa=label(target), comparisons={}, quality={}, warnings=[])
    try:
        ipa, meta, report, frames = read_clip(Path(folder), target)
        result.update(segment_id=meta["segment_id"], target_ipa=ipa)
        ref = read_json(Path(reference_path).read_text(encoding="utf-8"))
        if ref["reference_version"] != 2 or ref["config"] != CONFIG:
            raise ValueError("Unsupported reference_version or config")
        if ref.get("model_sha256") not in (None, MODEL_SHA256):
            raise ValueError("Reference model_sha256 mismatch")
        result["archive_sha256"] = ref["archive_sha256"]
        result["quality"] = {k: report[k] for k in ("frame_count", "tracked_frames", "tracking_ratio")}
        if ipa not in PRACTICE_TARGETS or len(ref["samples"].get(ipa, [])) < MIN_SAMPLES:
            return dict(result, status="unsupported_target", reasons=["insufficient_reference"])
        sample = summarize_clip(dict(meta, ipa=ipa), frames, report)
        result["quality"] = sample["quality"]
        result.update(compare_sample(sample, ipa, ref))
        json.dumps(result, allow_nan=False)
    except InsufficientInput as exc:
        result.update(status="insufficient_input", reasons=[str(exc)])
    except (ValueError, KeyError, OSError, TypeError, IndexError, AttributeError, OverflowError) as exc:
        result.update(status="invalid_input", reasons=[str(exc)], comparisons={}, quality={})
    return result

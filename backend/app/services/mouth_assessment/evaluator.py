"""Compare one isolated recording. No acoustic verdicts or correctness scores."""
import csv
import math
import json
from pathlib import Path

from .features import BLENDSHAPES, MODEL_SHA256
from .matching import DISTANCES, OPEN, WIDTH, compare, distances, fit, pair_metrics
from .reference import (CONFIG, DEFAULT_REFERENCE, MIN_SAMPLES, TARGETS, InsufficientInput,
                        identity, label, summarize_clip)
from .temporal import CLOSED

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
    if target not in TARGETS or len(training) < MIN_SAMPLES:
        return dict(status="unsupported_target", reasons=["insufficient_reference"])
    excluded = len(pool) - len(training)
    profile = fit(training) if excluded else reference["profiles"][target]
    if profile["count"] != len(training):
        raise ValueError("Invalid reference count")
    seq = sample["sequence"]
    if target != "m" and all(row[2] <= CLOSED for row in seq):
        raise InsufficientInput("no_visible_opening")
    if target in ("m", "p"):
        for a, b in zip(seq, seq[1:]):
            if b[0] - a[0] > 60 and min(a[2], b[2]) <= CLOSED:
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
        if key in ("closed_ms", "release") and target not in ("m", "p"):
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
        if key in DISTANCES:
            if key == "dtw" and target not in ("p", "m"):
                comparisons[key]["diagnostic_only"] = True
            elif result["direction"] == "above":
                reasons.append(key + "_above_reference")
        elif key in (WIDTH, OPEN, "closed_ms", "release") and result["direction"] != "within":
            reasons.append(key + "_" + result["direction"])
    if target in ("m", "p") and not values["closed_ms"]:
        reasons.append("closure_not_observed")
    if target == "p" and values["closed_ms"] and not values["release"]:
        reasons.append("release_not_observed")
    if target == "m" and values["closed_ms"] > .95 * duration:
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
        if ipa not in TARGETS or len(ref["samples"].get(ipa, [])) < MIN_SAMPLES:
            return dict(result, status="unsupported_target", reasons=["insufficient_reference"])
        sample = summarize_clip(meta, frames, report)
        result["quality"] = sample["quality"]
        result.update(compare_sample(sample, ipa, ref))
        json.dumps(result, allow_nan=False)
    except InsufficientInput as exc:
        result.update(status="insufficient_input", reasons=[str(exc)])
    except (ValueError, KeyError, OSError, TypeError, IndexError, AttributeError, OverflowError) as exc:
        result.update(status="invalid_input", reasons=[str(exc)], comparisons={}, quality={})
    return result

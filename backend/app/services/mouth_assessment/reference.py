"""Build versioned reference data and apply identical preprocessing to learner clips."""
import csv
import hashlib
import io
import json
import math
from collections import defaultdict
from pathlib import Path
from statistics import median
from zipfile import ZipFile

import numpy as np

from .features import BLENDSHAPES, INNER_LIPS, OUTER_LIPS
from .matching import OPEN, WIDTH, fit, representative
from .quality import ClipQuality, MIN_COVERAGE
from .sounds import PRACTICE_TARGETS, TARGETS, needs_contact
from .temporal import (
    BAND, CLOSED, MAX_GAP_MS, MIN_FRAMES, STEPS, bilabial_movement,
    inner_gap, movement, timing_limits,
)

LIPS = [str(i) for i in OUTER_LIPS + INNER_LIPS]
MIN_SAMPLES = 5
CONFIG = dict(min_frames=MIN_FRAMES, max_gap_ms=MAX_GAP_MS, min_coverage=MIN_COVERAGE,
              closed_ratio=CLOSED, dtw_steps=STEPS, dtw_band=BAND, min_samples=MIN_SAMPLES)
DATA = Path(__file__).resolve().parents[4] / "training/data/collected/mouth_dataset"
DEFAULT_ZIP = DATA / "mouth_dataset.zip"
DEFAULT_REFERENCE = DATA / "mouth_reference_v2.json"


class InsufficientInput(ValueError):
    pass


def label(value):
    return value.strip().strip("/").strip()


def identity(row):
    return (row["source_id"], int(row["start_ms"]), int(row["end_ms"]))


def number(value, name):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f"Invalid {name}")
    return value


def summarize_clip(meta, frames, report=None):
    source, start, end = identity(meta)
    duration = end - start
    if not source or start < 0 or duration <= 0 or not meta["segment_id"]:
        raise ValueError("Invalid source_id, segment_id or time range")
    if len(frames) != int(meta["frame_count"]):
        raise ValueError("frame_count mismatch")
    quality = ClipQuality()
    usable = []
    lip_gaps = []
    contact = needs_contact(meta.get("ipa"))
    previous = -1
    sizes = set()
    for f in frames:
        t = number(f["relative_ms"], "relative_ms")
        absolute = number(f["timestamp_ms"], "timestamp_ms")
        if f["segment_id"] != meta["segment_id"]:
            raise ValueError("segment_id mismatch")
        if not previous < t < duration or t < 0 or abs(absolute - start - t) > 1e-4:
            raise ValueError("Invalid timestamp_ms or relative_ms")
        previous = t
        w, h = number(f["width"], "width"), number(f["height"], "height")
        if min(w, h) <= 0 or type(w) is not int or type(h) is not int:
            raise ValueError("Invalid width or height")
        sizes.add((w, h))
        if f["status"] == "tracked":
            pts = f["landmarks"]
            if list(pts) != LIPS:
                raise ValueError("Invalid landmark order")
            xy = np.asarray(list(pts.values()), dtype=float)
            if xy.shape != (40, 2) or not np.isfinite(xy).all():
                raise ValueError("Invalid landmarks")
            metrics = f["metrics"]
            values = {key: number(metrics[key], key) for key in (WIDTH, OPEN, "mouth_aspect_ratio")}
            if min(values.values()) < 0 or values[WIDTH] == 0 or number(metrics["eye_span_px"], "eye_span_px") <= 0:
                raise ValueError("Invalid mouth geometry")
            for key, val in metrics["blendshapes"].items():
                if key in BLENDSHAPES:
                    values[key] = number(val, key)
            pixels = xy * [w, h]
            if contact:
                lip_gaps.append(inner_gap(dict(zip(LIPS, pixels)), metrics["eye_span_px"]))
            usable.append((t, values, pixels))
        elif (f["status"] not in ("no_face", "multiple_faces", "corrupt_frame", "invalid_landmarks")
              or f["metrics"] is not None or f["landmarks"] is not None):
            raise ValueError("Invalid frame status or payload")
        quality.add(f)
    if not frames:
        raise InsufficientInput("empty_clip")
    q = quality.report(duration)
    if q["tracked_frames"] != int(meta["tracked_frames"]):
        raise ValueError("tracked_frames mismatch")
    if report is not None:
        for key in ("frame_count", "tracked_frames", "tracking_ratio", "statuses",
                    "frames_missing_blendshapes", "missing_counts"):
            if report[key] != q[key]:
                raise ValueError(f"quality_report mismatch: {key}")
    if q["tracking_ratio"] < MIN_COVERAGE:
        raise InsufficientInput("low_tracking_coverage")
    if len(usable) < MIN_FRAMES:
        raise InsufficientInput("too_few_frames")
    if len(sizes) > 1:
        raise InsufficientInput("resolution_changed")
    seq = [[t, v[WIDTH], v[OPEN]] for t, v, _ in usable]
    times, widths, openings = np.asarray(seq).T
    capture_limit, contact_limit = timing_limits([f["relative_ms"] for f in frames])
    gaps = np.diff(np.r_[0, times, duration])
    # Relax the interval only for adjacent decoded frames. Keep the original
    # 100 ms budget across missed face observations and at clip boundaries.
    indices = np.flatnonzero([f["status"] == "tracked" for f in frames])
    limits = np.where(np.diff(indices) == 1, capture_limit, MAX_GAP_MS)
    if (max(gaps[0], gaps[-1]) > MAX_GAP_MS + 1e-4
            or np.any(gaps[1:-1] > limits + 1e-4)):
        raise InsufficientInput("tracking_gap")
    q["contact_interval_limit_ms"] = contact_limit
    q["max_capture_interval_ms"] = capture_limit
    if lip_gaps:
        phases, windows = bilabial_movement(times, openings, lip_gaps, widths, duration, meta["ipa"])
    else:
        phases, windows = movement(times, openings, duration)
    if max(np.ptp(widths), np.ptp(openings)) < .001 and not phases["closed_ms"]:
        raise InsufficientInput("no_visible_motion")
    central = [item for item in usable if .25 * duration <= item[0] <= .75 * duration]
    if len(central) < 3:
        raise InsufficientInput("missing_middle")
    measures = {}
    for key in (WIDTH, OPEN, "mouth_aspect_ratio", *BLENDSHAPES):
        samples = [v[key] for _, v, _ in central if key in v]
        if len(samples) >= len(central) * MIN_COVERAGE:
            measures[key] = median(samples)
    for key in (WIDTH, OPEN):
        measures["full_" + key] = median(v[key] for _, v, _ in usable)
    try:
        shape = representative([points for _, _, points in central])
    except ValueError as exc:
        raise InsufficientInput("degenerate_contour") from exc
    return dict(segment_id=meta["segment_id"], source_id=source, start_ms=start, end_ms=end,
                quality=q, values={**measures, **phases}, windows=windows, shape=shape, sequence=seq)


def build(path=DEFAULT_ZIP, *, targets=TARGETS):
    groups = defaultdict(list)
    rejected = {}
    with ZipFile(path) as archive:
        with archive.open("segments.csv") as source:
            rows = [r for r in csv.DictReader(io.TextIOWrapper(source, encoding="utf-8-sig"))
                    if r["ipa"] in targets]
        frames = {row["segment_id"]: [] for row in rows}
        if len(frames) != len(rows):
            raise ValueError("Duplicate segment_id")
        with archive.open("mouth_frames.jsonl") as stream:
            for line in stream:
                frame = json.loads(line)
                if frame["segment_id"] in frames:
                    frames[frame["segment_id"]].append(frame)
    seen = set()
    for row in rows:
        key = row["segment_id"]
        if identity(row) in seen:
            rejected[key] = "duplicate_interval"
            continue
        try:
            sample = summarize_clip(row, frames[key])
        except InsufficientInput as exc:
            rejected[key] = str(exc)
            continue
        seen.add(identity(row))
        groups[row["ipa"]].append(sample)
    profiles = {ipa: fit(pool) for ipa, pool in groups.items() if len(pool) >= MIN_SAMPLES}
    return dict(reference_version=2, experimental=True, config=CONFIG, model_sha256=None,
                archive_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                speakers=len({r["speaker_id"] for r in rows}), samples=dict(groups),
                profiles=profiles, rejected=rejected)


def save_json(path, result):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2)
    with path.open("x", encoding="utf-8") as file:
        file.write(text + "\n")

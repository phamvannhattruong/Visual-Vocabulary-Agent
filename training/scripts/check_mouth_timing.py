"""Replay the entire IPA ZIP under deterministic frame timing variations."""
import argparse
import csv
import io
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend.app.services.mouth_assessment.evaluator import compare_sample
from backend.app.services.mouth_assessment.sounds import PRACTICE_TARGETS, Motion, PRACTICE, needs_contact
from backend.app.services.mouth_assessment.reference import (
    DEFAULT_ZIP, build, InsufficientInput, save_json, summarize_clip,
)


def variants(frames):
    yield "original", frames
    # Decimate the 30 fps source using both sampling phases, preserving actual PTS.
    yield "half_even", frames[::2]
    yield "half_odd", frames[1::2]
    # Simulate a skipped capture, not a failed detector observation.
    yield "half_drop", [f for i, f in enumerate(frames[::2]) if i % 12 != 6]
    yield "long_gap", [f for i, f in enumerate(frames) if not 3 <= i < 10]


def replay(path=DEFAULT_ZIP):
    with ZipFile(path) as archive:
        with archive.open("segments.csv") as stream:
            rows = list(csv.DictReader(io.TextIOWrapper(stream, encoding="utf-8-sig")))
        groups = defaultdict(list)
        with archive.open("mouth_frames.jsonl") as stream:
            for row in map(json.loads, stream):
                groups[row["segment_id"]].append(row)

    ref = build(path, targets=PRACTICE_TARGETS)
    comparisons = defaultdict(Counter)
    summary = defaultdict(Counter)
    sounds = defaultdict(lambda: defaultdict(Counter))
    for row in rows:
        ipa = row["ipa"]
        original_ok = False
        for mode, frames in variants(groups.pop(row["segment_id"])):
            if mode != "original" and not original_ok:
                break
            meta = dict(row, frame_count=len(frames),
                        tracked_frames=sum(f["status"] == "tracked" for f in frames))
            try:
                sample = summarize_clip(meta, frames)
            except InsufficientInput as exc:
                status = str(exc)
            else:
                status = "usable"
                if mode == "original":
                    original_ok = True
                values = sample["values"]
                if needs_contact(ipa) and not values["closed_ms"]:
                    status = "missed_closure"
                elif PRACTICE.get(ipa) is Motion.CLOSE_RELEASE and not values["release"]:
                    status = "missed_release"
                if ipa in PRACTICE_TARGETS:
                    # compare_sample excludes the source interval, including all
                    # decimated versions, by video hash and original timestamps.
                    try:
                        result = compare_sample(sample, ipa, ref)
                        outcome = result["status"]
                        if "closure_not_observed" in result.get("reasons", []):
                            outcome = "missed_closure"
                        elif "release_not_observed" in result.get("reasons", []):
                            outcome = "missed_release"
                    except InsufficientInput as exc:
                        outcome = str(exc)
                    comparisons[mode][outcome] += 1
            if ipa in PRACTICE_TARGETS and status not in ("usable", "missed_closure", "missed_release"):
                comparisons[mode][status] += 1
            summary[mode][status] += 1
            sounds[ipa][mode][status] += 1
    return dict(segments=len(rows), sounds=len(sounds), summary=summary, practice=comparisons, by_sound=sounds)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ZIP)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = replay(args.archive)
    print(json.dumps(report["summary"], indent=2))
    print(json.dumps(report["practice"], indent=2))
    if args.output:
        save_json(args.output, report)

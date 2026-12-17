"""Audit a mouth_dataset export and build descriptive, experimental IPA profiles."""
import argparse
import csv
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median, quantiles


DEFAULT = Path(__file__).resolve().parents[1] / "data/collected/mouth_dataset"
FEATURES = ("mouth_width_ratio", "mouth_opening_ratio", "mouth_aspect_ratio")
MIN_COVERAGE = 0.90  # Screening heuristic, not a pronunciation threshold.
BINS = 10


def summarize(values):
    cuts = quantiles(values, n=10, method="inclusive") if len(values) > 1 else values * 9
    return dict(p10=cuts[0], median=median(values), p90=cuts[-1])


def analyze(folder):
    with (folder / "segments.csv").open(encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))
    segments = {row["segment_id"]: row for row in rows}
    if not rows or len(segments) != len(rows):
        raise ValueError("Empty dataset or duplicate segment IDs")

    statuses = defaultdict(Counter)
    samples = defaultdict(list)
    with (folder / "mouth_frames.jsonl").open(encoding="utf-8") as source:
        for line in source:
            frame = json.loads(line)
            key = frame["segment_id"]
            row = segments[key]
            start, end = int(row["start_ms"]), int(row["end_ms"])
            time = frame["timestamp_ms"]
            if not start <= time < end:
                raise ValueError(f"Timestamp outside segment {key}")
            statuses[key][frame["status"]] += 1
            if frame["status"] == "tracked":
                values = {k: frame["metrics"][k] for k in FEATURES}
                if all(v is not None and math.isfinite(v) and v >= 0 for v in values.values()):
                    samples[key].append((int(BINS * (time - start) / (end - start)), values))

    counts = Counter(row["ipa"] for row in rows)
    accepted = defaultdict(list)
    review = []
    for key, row in segments.items():
        total = int(row["frame_count"])
        if statuses[key].total() != total or statuses[key]["tracked"] != int(row["tracked_frames"]):
            raise ValueError(f"Frame counts disagree for {key}")
        coverage = len(samples[key]) / total if total else 0
        if coverage < MIN_COVERAGE:
            review.append({**row, "usable_fraction": round(coverage, 4), "statuses": statuses[key]})
        else:
            accepted[row["ipa"]].append(samples[key])

    profiles = {}
    for ipa, count in counts.items():
        clips = accepted[ipa]
        # Each clip contributes once, regardless of duration. Never fill tracking gaps with zeros.
        stats = {k: summarize([median(v[k] for _, v in clip) for clip in clips])
                 for k in FEATURES} if clips else {}
        trajectory = []
        for index in range(BINS):
            groups = [[v for i, v in clip if i == index] for clip in clips]
            groups = [group for group in groups if group]
            point = {k: median(median(v[k] for v in group) for group in groups)
                     for k in FEATURES} if groups else {}
            trajectory.append({"clips": len(groups), **point})
        profiles[ipa] = dict(total=count, accepted=len(clips), segment_medians=stats,
                             trajectory=trajectory)

    totals = sum(statuses.values(), Counter())
    report = dict(segments=len(rows), speakers=len({r["speaker_id"] for r in rows}),
                  sources=len({r["source_id"] for r in rows}), frames=totals.total(),
                  statuses=totals, ipa_counts=counts, min_coverage=MIN_COVERAGE,
                  accepted=len(rows) - len(review), review=review)
    reference = dict(experimental=True, min_coverage=MIN_COVERAGE, time_bins=BINS,
                     speakers=report["speakers"], profiles=profiles)
    return report, reference


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", default=DEFAULT)
    folder = parser.parse_args().folder
    report, reference = analyze(folder)
    for name, data in (("dataset_report", report), ("mouth_reference", reference)):
        (folder / f"{name}.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{report['accepted']}/{report['segments']} segments accepted")

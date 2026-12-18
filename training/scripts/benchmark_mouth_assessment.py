"""Leave out each source interval. Rankings measure internal separation only."""
import argparse
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import json
import time
from statistics import median
from uuid import uuid4

from backend.app.services.mouth_assessment.evaluator import compare_sample
from backend.app.services.mouth_assessment.matching import OPEN, WIDTH, distances, fit, pair_metrics
from backend.app.services.mouth_assessment.reference import (
    CONFIG, DEFAULT_REFERENCE, MIN_SAMPLES, TARGETS, InsufficientInput, identity, save_json,
)


def benchmark(reference):
    start = time.perf_counter()
    pairs = {}
    samples = reference["samples"]

    def measure(left, right):
        # Only pairwise, training-independent geometry is cached.
        key = tuple(sorted((identity(left), identity(right))))
        if key not in pairs:
            pairs[key] = pair_metrics(left, right)
        return pairs[key]

    trials = []
    summary = {}
    for ipa in TARGETS:
        rows = []
        for sample in samples.get(ipa, []):
            trial = dict(ipa=ipa, segment_id=sample["segment_id"])
            trials.append(trial)
            try:
                result = compare_sample(sample, ipa, reference)
            except InsufficientInput as exc:
                trial.update(status="insufficient_input", reason=str(exc))
                continue
            trial["status"] = result["status"]
            if result["status"] != "compared":
                continue
            costs = {}
            for name in TARGETS:
                pool = [x for x in samples.get(name, []) if identity(x) != identity(sample)]
                if len(pool) < MIN_SAMPLES:
                    continue
                profile = fit(pool, measure)
                d = distances(sample, pool, measure, profile["medoid"])
                def deviation(prefix):
                    return sum(abs(sample["values"][prefix+k] - profile["stats"][prefix+k]["median"])
                               for k in (WIDTH, OPEN))
                costs[name] = dict(middle=deviation(""), full=deviation("full_"),
                                   shape=(d["outer_rms"] + d["inner_rms"]) / 2,
                                   dtw=d["dtw"], ten_bins=d["ten_bins"])
            trial["distances"] = costs
            trial["training_count"] = result["reference_count"]
            rows.append(trial)
        metrics = {}
        if rows and len(rows[0]["distances"]) > 1:
            for method in rows[0]["distances"][ipa]:
                own, alternatives = [], []
                for row in rows:
                    scores = row["distances"]
                    own.append(scores[ipa][method])
                    alternatives.append(min((v[method], k) for k, v in scores.items() if k != ipa))
                metrics[method] = {
                    "median_within": median(own),
                    "median_nearest_other": median(x[0] for x in alternatives),
                    "strictly_closer_count": sum(v < other[0] for v, other in zip(own, alternatives)),
                    "other_targets_closer_or_tied": [other[1] for v, other in zip(own, alternatives)
                                                    if v >= other[0]],
                }
        summary[ipa] = dict(compared=len(rows), rejected=len(samples.get(ipa, [])) - len(rows),
                            methods=metrics)
    return dict(experimental=True, protocol="leave_one_source_interval_out",
                archive_sha256=reference["archive_sha256"], speakers=reference["speakers"],
                config=CONFIG, targets=summary, trials=trials,
                elapsed_seconds=round(time.perf_counter() - start, 3))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, default=DEFAULT_REFERENCE)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    ref = json.loads(args.reference.read_text(encoding="utf-8"))
    if ref["reference_version"] != 2 or ref["config"] != CONFIG:
        parser.error("Incompatible reference")
    report = benchmark(ref)
    if sys.platform == "win32":
        try:
            import psutil
        except ImportError:
            pass
        else:
            report["peak_process_bytes"] = psutil.Process().memory_info().peak_wset
    else:
        import resource
        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        report["peak_process_bytes"] = rss if sys.platform == "darwin" else rss * 1024
    output = args.output or args.reference.parent / "benchmarks" / uuid4().hex / "benchmark.json"
    save_json(output, report)
    print(f"{len(report['trials'])} trials in {report['elapsed_seconds']} s. {output}")

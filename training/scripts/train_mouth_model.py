"""Benchmark first, then export experimental linear models and verify JSON replay."""
import argparse
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from uuid import uuid4

import numpy as np
from threadpoolctl import threadpool_limits

from backend.app.services.mouth_assessment.ml_features import FEATURE_SETS, VERSION, predict_rows
from backend.app.services.mouth_assessment.reference import CONFIG, DEFAULT_REFERENCE, save_json
from training.scripts.benchmark_mouth_ml import ALGORITHMS, DEFAULT_RUNS, benchmark, load_data, pipeline


def export_model(fitted, algo, variant, meta, samples):
    imputer, scaler, clf = fitted.steps
    return dict(version=VERSION, experimental=True, task="visual_pattern", algorithm=algo,
                variant=variant, features=FEATURE_SETS[variant], config=CONFIG,
                archive_sha256=meta["archive_sha256"], reference_sha256=meta["reference_sha256"],
                classes=clf[1].classes_.tolist(), impute=imputer[1].statistics_.tolist(),
                mean=scaler[1].mean_.tolist(), scale=scaler[1].scale_.tolist(),
                coef=clf[1].coef_.tolist(), bias=clf[1].intercept_.tolist(),
                training_intervals=[{k: sample[k] for k in ("source_id", "start_ms", "end_ms")}
                                    for sample in samples])


def train(reference, output):
    if output.exists():
        raise FileExistsError(f"Choose a new run directory: {output}")
    samples, labels, features, meta = load_data(reference)
    report = benchmark(samples, labels, features, meta)
    output.mkdir(parents=True, exist_ok=False)
    save_json(output / "benchmark.json", report)
    with threadpool_limits(limits=1):
        for variant, x in features.items():
            for algo in ALGORITHMS:
                model = pipeline(algo).fit(x, labels)
                path = output / f"{algo}_{variant}.json"
                save_json(path, export_model(model, algo, variant, meta, samples))
                replay = predict_rows(json.loads(path.read_text(encoding="utf-8")), x)
                np.testing.assert_array_equal(replay, model.predict(x))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, default=DEFAULT_REFERENCE)
    parser.add_argument("--output", type=Path, default=DEFAULT_RUNS / uuid4().hex)
    args = parser.parse_args()
    result = train(args.reference, args.output)
    for method, stats in result["summary"].items():
        print(f"{method:32} {stats['correct']}/{stats['total']} macro-F1={stats['macro_f1']:.4f}")
    print(args.output)

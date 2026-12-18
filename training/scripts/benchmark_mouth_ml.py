"""Leakage-controlled comparisons on one row per recording interval."""
import argparse
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import hashlib
import platform
import time
from collections import Counter
from uuid import uuid4

import numpy as np
import sklearn
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix, f1_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import LinearSVC
from threadpoolctl import threadpool_limits

from backend.app.services.mouth_assessment.matching import OPEN, WIDTH, distances, fit, pair_metrics
from backend.app.services.mouth_assessment.ml_features import FEATURE_SETS, VERSION, overlaps, vector
from backend.app.services.mouth_assessment.reference import (
    CONFIG, DEFAULT_REFERENCE, MIN_SAMPLES, TARGETS, identity, save_json,
)

ALGORITHMS = ("logistic", "linear_svm")
PARAMS = dict(C=1.0, max_iter=3000, random_state=42)
DEFAULT_RUNS = DEFAULT_REFERENCE.parent.parent / "mouth_ml"


def pipeline(name):
    classifiers = {"logistic": LogisticRegression(solver="lbfgs", **PARAMS),
                   "linear_svm": LinearSVC(dual=False, **PARAMS)}
    return make_pipeline(SimpleImputer(strategy="median", keep_empty_features=True),
                         StandardScaler(), classifiers[name])


def load_data(path):
    raw = path.read_bytes()
    ref = json.loads(raw)
    if ref["reference_version"] != 2 or ref["config"] != CONFIG:
        raise ValueError("Incompatible Module 2.1 reference")
    samples, labels = [], []
    for ipa in TARGETS:
        group = ref["samples"].get(ipa, [])
        if len(group) <= MIN_SAMPLES:
            raise ValueError(f"Not enough clips for {ipa}")
        for sample in group:
            if sample["quality"]["tracking_ratio"] < CONFIG["min_coverage"]:
                raise ValueError("Rebuild the reference: low tracking coverage")
            samples.append(sample)
            labels.append(ipa)
    if len({x["segment_id"] for x in samples}) != len(samples):
        raise ValueError("Duplicate segment identifiers")
    features = {name: np.stack([vector(s, name) for s in samples]) for name in FEATURE_SETS}
    meta = dict(feature_version=VERSION, config=CONFIG, archive_sha256=ref["archive_sha256"],
                reference_sha256=hashlib.sha256(raw).hexdigest(), speakers=ref["speakers"],
                labels=list(TARGETS), counts=dict(Counter(labels)), rejected=ref["rejected"],
                versions=dict(python=platform.python_version(), numpy=np.__version__, sklearn=sklearn.__version__),
                feature_sets=FEATURE_SETS, parameters=PARAMS, missing_values="fold_training_median",
                protocol="leave_one_interval_out_excluding_overlaps", experimental=True)
    return samples, np.array(labels), features, meta


def fold_indices(samples, index):
    return [i for i, sample in enumerate(samples) if not overlaps(sample, samples[index])]


def baseline(test, pool, measure):
    """Fit 2.1 statistics from the same training rows without reading true test labels."""
    profile = fit(pool, measure)
    d = distances(test, pool, measure, profile["medoid"])
    difference = sum(abs(test["values"][key] - profile["stats"][key]["median"])
                     for key in (WIDTH, OPEN))
    return {"middle": difference, "shape": (d["outer_rms"] + d["inner_rms"]) / 2, "dtw": d["dtw"]}


def nearest(costs):
    ordered = sorted((v, label) for label, v in costs.items())
    return None if np.isclose(ordered[0][0], ordered[1][0], rtol=0, atol=1e-12) else ordered[0][1]


def metrics(truth, guesses):
    pred = [x if x is not None else "tie" for x in guesses]
    labels = [*TARGETS, "tie"]
    return dict(correct=sum(int(a == b) for a, b in zip(truth, pred)), total=len(pred),
                ties=pred.count("tie"), macro_f1=float(f1_score(truth, pred, labels=list(TARGETS),
                                                                average="macro", zero_division=0)),
                confusion=confusion_matrix(truth, pred, labels=labels)[:-1].tolist())


def benchmark(samples, labels, features, meta):
    start = time.perf_counter()
    trials, pairs = [], {}
    latency = {}

    def measure(a, b):
        # Raw pair costs are independent of the fold. Never cache fitted profiles.
        key = tuple(sorted((identity(a), identity(b))))
        if key not in pairs:
            pairs[key] = pair_metrics(a, b)
        return pairs[key]

    with threadpool_limits(limits=1):
        for i, test in enumerate(samples):
            train = fold_indices(samples, i)
            if i in train:
                raise ValueError("Invalid interval")
            costs = {}
            for name in TARGETS:
                pool = [samples[j] for j in train if labels[j] == name]
                if len(pool) < MIN_SAMPLES:
                    raise ValueError(f"Insufficient independent training samples for {name}")
                costs[name] = baseline(test, pool, measure)
            predictions = {"baseline_" + k: nearest({name: c[k] for name, c in costs.items()})
                           for k in ("middle", "shape", "dtw")}
            for variant, x in features.items():
                for algo in ALGORITHMS:
                    name = f"{algo}_{variant}"
                    model = pipeline(algo).fit(x[train], labels[train])
                    t = time.perf_counter_ns()
                    predictions[name] = str(model.predict(x[i:i+1])[0])
                    latency.setdefault(name, []).append((time.perf_counter_ns() - t) / 1e6)
                    if variant == "geometry":
                        trimmed = vector(test, "geometry", trim=.05)
                        predictions[name + "_trim5"] = str(model.predict([trimmed])[0])
                    if variant == "full":
                        missing = x[i].copy()
                        missing[FEATURE_SETS["full"].index("jawOpen")] = np.nan
                        predictions[name + "_missing_jaw"] = str(model.predict([missing])[0])
            trials.append(dict(segment_id=test["segment_id"], target=str(labels[i]),
                               training_count=len(train), excluded=[s["segment_id"]
                               for j, s in enumerate(samples) if j not in train], predictions=predictions))
    summary = {k: metrics(labels, [t["predictions"][k] for t in trials])
               for k in trials[0]["predictions"]}
    for key, times in latency.items():
        summary[key]["median_predict_ms"] = float(np.median(times))
    return dict(**meta, summary=summary, trials=trials, elapsed_seconds=time.perf_counter() - start,
                confusion_columns=[*TARGETS, "tie"], tie_policy="abstain_count_as_miss")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, default=DEFAULT_REFERENCE)
    parser.add_argument("--output", type=Path, default=DEFAULT_RUNS / uuid4().hex / "benchmark.json")
    args = parser.parse_args()
    report = benchmark(*load_data(args.reference))
    save_json(args.output, report)
    print(args.output)

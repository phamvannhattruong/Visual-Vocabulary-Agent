"""Label-independent features and NumPy inference for isolated visual patterns."""
import numpy as np

from .features import BLENDSHAPES
from .matching import OPEN, WIDTH
from .reference import CONFIG, TARGETS
from .temporal import movement

VERSION = 1
STATIC = (WIDTH, OPEN)
GEOMETRY = STATIC + ("opening_range", "closed_fraction", "release")
FEATURE_SETS = {"static": STATIC, "geometry": GEOMETRY, "full": GEOMETRY + BLENDSHAPES}


def vector(sample, variant="full", trim=0.0):
    """Trim equal fractions at both edges for the cut-sensitivity experiment."""
    if not 0 <= trim < .5:
        raise ValueError("Invalid trim fraction")
    v = sample["values"]
    duration = sample["end_ms"] - sample["start_ms"]
    seq = np.asarray(sample["sequence"], dtype=float)
    if (duration <= 0 or seq.ndim != 2 or seq.shape[1] != 3 or len(seq) < CONFIG["min_frames"]
            or not np.isfinite(seq).all() or np.any(np.diff(seq[:, 0]) <= 0)
            or seq[0, 0] < 0 or seq[-1, 0] >= duration):
        raise ValueError("Invalid timed mouth sequence")
    if trim:
        cut = duration * trim
        seq = seq[(seq[:, 0] >= cut) & (seq[:, 0] < duration - cut)].copy()
        seq[:, 0] -= cut
        duration -= 2 * cut
    t, width, opening = seq.T
    mid = (t >= .25 * duration) & (t <= .75 * duration)
    if mid.sum() < 3:
        raise ValueError("Insufficient central frames")
    phases, _ = movement(t, opening, duration)
    features = {
        WIDTH: np.median(width[mid]), OPEN: np.median(opening[mid]),
        "opening_range": np.ptp(opening), "closed_fraction": phases["closed_ms"] / duration,
        "release": phases["release"],
        **{k: v.get(k, np.nan) for k in BLENDSHAPES},
    }
    x = np.array([features[k] for k in FEATURE_SETS[variant]], dtype=float)
    if np.isinf(x).any() or not np.isfinite(x[:len(GEOMETRY)]).all():
        raise ValueError("Invalid geometry or expression features")
    return x


def overlaps(left, right):
    """Half-open intervals in the same recording may share frames even with different IDs."""
    return (left["source_id"] == right["source_id"]
            and left["start_ms"] < right["end_ms"] and right["start_ms"] < left["end_ms"])


def model_parameters(model):
    """Replay a fitted median imputer, scaler and linear classifier without pickle."""
    if (model["version"] != VERSION or model["config"] != CONFIG
            or model["variant"] not in FEATURE_SETS
            or tuple(model["features"]) != FEATURE_SETS[model["variant"]]
            or tuple(model["classes"]) != tuple(sorted(TARGETS))):
        raise ValueError("Incompatible visual model or feature order")
    d = len(model["features"])

    def array(key, shape):
        data = np.asarray(model[key], dtype=float)
        if data.shape != shape or not np.isfinite(data).all():
            raise ValueError(f"Invalid model parameter: {key}")
        return data

    scale = array("scale", (d,))
    if np.any(scale <= 0):
        raise ValueError("Invalid feature scale")
    return (array("impute", (d,)), array("mean", (d,)), scale,
            array("coef", (len(TARGETS), d)), array("bias", (len(TARGETS),)))


def predict_rows(model, rows):
    impute, mean, scale, coef, bias = model_parameters(model)
    x = np.asarray(rows, dtype=float)
    if (x.ndim != 2 or x.shape[1] != len(scale) or np.isinf(x).any()
            or not np.isfinite(x[:, :len(GEOMETRY)]).all()):
        raise ValueError("Invalid feature matrix")
    filled = np.where(np.isnan(x), impute, x)
    z = (filled - mean) / scale
    scores = z @ coef.T + bias
    return np.asarray(model["classes"])[scores.argmax(axis=1)]

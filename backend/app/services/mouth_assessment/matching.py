"""Robust per-clip statistics and rotation-only alignment of centered contours."""
from statistics import median

import numpy as np

from .temporal import dtw, resample

WIDTH = "mouth_width_ratio"
OPEN = "mouth_opening_ratio"
SHAPE_KEYS = ("outer_rms", "inner_rms")
DISTANCES = (*SHAPE_KEYS, "dtw", "ten_bins")


def normalize(points):
    centered = np.asarray(points, dtype=float)
    centered = centered - centered.mean(axis=0)
    scale = np.sqrt(np.mean(np.sum(centered ** 2, axis=1)))
    if not np.isfinite(scale) or scale < 1e-8:
        raise ValueError("degenerate_contour")
    return centered / scale


def align(shape, target):
    # Proper orthogonal Procrustes: forbid a reflection even on mirrored input.
    u, _, vt = np.linalg.svd(shape.T @ target)
    if np.linalg.det(u @ vt) < 0:
        u[:, -1] *= -1
    return shape @ u @ vt


def representative(contours):
    shapes = [normalize(points) for points in contours]
    anchor = shapes[len(shapes) // 2]
    return normalize(np.median([align(s, anchor) for s in shapes], axis=0)).tolist()


def shape_error(left, right):
    target = np.asarray(right)
    delta = align(np.asarray(left), target) - target
    rms = np.sqrt(np.mean(np.sum(delta.reshape(2, 20, 2) ** 2, axis=2), axis=1))
    return tuple(map(float, rms))


def summary(values):
    center = median(values)
    lo, hi = np.percentile(values, [10, 90])
    return dict(median=center, mad=median(abs(v - center) for v in values),
                p10=float(lo), p90=float(hi), count=len(values))


def compare(value, stats):
    diff = value - stats["median"]
    direction = "within"
    if value < stats["p10"]:
        direction = "below"
    elif value > stats["p90"]:
        direction = "above"
    return {"value": value, "reference": stats, "direction": direction,
            "delta": diff, "mad_units": diff / stats["mad"] if stats["mad"] else None}


def pair_metrics(a, b):
    outer, inner = shape_error(a["shape"], b["shape"])
    x, y = a["sequence"], b["sequence"]
    bins = np.linalg.norm(resample(x, 10) - resample(y, 10), axis=1)
    return dict(outer_rms=outer, inner_rms=inner, dtw=dtw(resample(x), resample(y)),
                ten_bins=float(bins.mean()))


def distances(sample, pool, measure, medoid):
    pairs = [measure(sample, other) for other in pool]
    return {key: pairs[medoid][key] if key in SHAPE_KEYS else median(p[key] for p in pairs)
            for key in DISTANCES}


def fit(pool, measure=pair_metrics):
    """Fit from training clips only. Calibrate distances using non-self neighbors."""
    names = sorted(set().union(*(r["values"] for r in pool)))
    stats = {}
    for name in names:
        values = [r["values"][name] for r in pool if name in r["values"]]
        if len(values) >= 3:
            stats[name] = summary(values)
    matrix = [[measure(a, b) if i != j else None for j, b in enumerate(pool)]
              for i, a in enumerate(pool)]
    totals = [sum(np.hypot(p["outer_rms"], p["inner_rms"]) for p in row if p)
              for row in matrix]
    medoid = int(np.argmin(totals))
    for key in DISTANCES:
        if key in SHAPE_KEYS:
            values = [row[medoid][key] for row in matrix if row[medoid]]
        else:
            values = [median(p[key] for p in row if p) for row in matrix]
        stats[key] = summary(values)
    return {"stats": stats, "medoid": medoid, "count": len(pool)}

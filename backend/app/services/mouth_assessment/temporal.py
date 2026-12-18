"""Time-domain evidence for isolated sounds. Inputs use ms and eye-span units."""
import numpy as np

STEPS = 32
BAND = 6
CLOSED = 0.03
MAX_GAP_MS = 100
MIN_FRAMES = 10


def movement(times, opening, duration):
    """Measure the longest near-closed run, not just the deepest single frame."""
    times = np.asarray(times)
    opening = np.asarray(opening)
    closed = opening <= CLOSED
    edges = np.flatnonzero(np.diff(np.r_[False, closed, False]))
    ends = np.r_[times, duration]
    if not len(edges):
        return {"closed_ms": 0.0, "release": 0.0}, {}
    start, end = max(edges.reshape(-1, 2), key=lambda pair: ends[pair[1]] - ends[pair[0]])
    stop = min(duration, ends[end] + 400)
    after = opening[(times >= ends[end]) & (times < stop)]
    delta = max(0.0, float(after.max() - np.median(opening[start:end]))) if after.size else 0.0
    return ({"closed_ms": float(ends[end] - ends[start]), "release": delta},
            {"closed_ms": [float(times[start]), float(ends[end])],
             "release": [float(ends[end]), float(stop)]})


def resample(sequence, steps=STEPS):
    """Only called after checking PTS gaps. Columns: time, width, opening."""
    rows = np.asarray(sequence, dtype=float)
    t = rows[:, 0]
    grid = np.linspace(t[0], t[-1], steps)
    return np.column_stack([np.interp(grid, t, col) for col in rows[:, 1:].T])


def dtw(left, right, band=BAND):
    """Bounded alignment, reporting mean cost per step on the minimum-cost path."""
    costs = np.linalg.norm(left[:, None, :] - right[None, :, :], axis=2)
    n, m = costs.shape
    if not n or not m or abs(n - m) > band:
        raise ValueError("DTW requires nonempty sequences within the alignment band")
    inf = (float("inf"), 0)
    previous = [(0., 0)] + [inf] * m
    for i in range(1, n + 1):
        current = [inf] * (m + 1)
        for j in range(max(1, i - band), min(m, i + band) + 1):
            cost, length = min(previous[j-1], previous[j], current[j-1])
            current[j] = (cost + costs[i-1, j-1], length + 1)
        previous = current
    cost, length = previous[m]
    return float(cost / length)

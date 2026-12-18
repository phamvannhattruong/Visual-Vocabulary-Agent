"""Time-domain evidence for isolated sounds. Inputs use ms and eye-span units."""
import numpy as np

from .sounds import Motion, PRACTICE

STEPS = 32
BAND = 6
CLOSED = 0.03
MAX_GAP_MS = 100
MIN_FRAMES = 10


def timing_limits(frame_times):
    """Allow a skipped camera capture at low FPS, but never bridge long gaps.

    Estimate the cadence from all decoded frames, including failed detections.
    A slower tracker must not make gaps appear safer.
    """
    cadence = float(np.median(np.diff(frame_times)))
    capture_limit = min(150., max(MAX_GAP_MS, 2.1 * cadence))
    contact_limit = min(MAX_GAP_MS, max(60., 1.7 * cadence))
    return capture_limit, contact_limit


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


def inner_gap(points, eye_span):
    """Median inner-lip separation perpendicular to the mouth, in eye-span units."""
    axis = points["291"] - points["61"]
    length = np.linalg.norm(axis)
    if not length:
        return float("inf")
    normal = np.array([-axis[1], axis[0]]) / (length * eye_span)
    return float(np.median([abs((points[b] - points[a]) @ normal)
                            for a, b in (("82", "87"), ("13", "14"), ("312", "317"))]))


def bilabial_movement(times, opening, gaps, widths, duration, target):
    """Detect sustained lip contact or a brief closure followed by a release.

    Keep the original movement() unchanged for the frozen SVM input features.
    """
    times = np.asarray(times)
    opening = np.asarray(opening)
    gaps = np.asarray(gaps)
    # Allow a small residual gap only with a clear reduction from this clip's
    # open phase. Bound it in both eye-span and mouth-width units.
    threshold = np.maximum(CLOSED, np.minimum(np.asarray(widths) * .09,
                           min(.05, .30 * np.percentile(opening, 90))))
    closed = (opening <= CLOSED) | ((gaps <= threshold) & (opening <= .065))
    # Bridge one jittery frame only if it is short and still near closure.
    closed[1:-1] |= (closed[:-2] & closed[2:] & (gaps[1:-1] <= .06)
                     & (opening[1:-1] <= .07) & (times[2:] - times[:-2] <= 90))
    edges = np.flatnonzero(np.diff(np.r_[False, closed, False]))
    ends = np.r_[times, duration]
    runs = []
    for start, end in edges.reshape(-1, 2):
        if end - start < 2:
            continue
        # Stop at the next closure rather than attributing a later syllable.
        stop = min(duration, ends[end] + 400)
        next_contact = np.flatnonzero(closed[end:])
        if len(next_contact):
            stop = min(stop, times[end + next_contact[0]])
        after = opening[(times >= ends[end]) & (times < stop)]
        baseline = np.median(opening[start:end])
        gain = float(after.max() - baseline) if after.size else 0.
        release = gain if gain >= .03 else 0.
        length = float(ends[end] - ends[start])
        # Resting lips before speaking may be closed longer than the actual
        # stop. Prefer a complete close/release cycle over that leading rest.
        released_stop = PRACTICE.get(target) is Motion.CLOSE_RELEASE and release > 0
        priority = (released_stop, released_stop and start > 0, length)
        runs.append((priority, {"closed_ms": length, "release": release},
                     {"closed_ms": [float(ends[start]), float(ends[end])],
                      "release": [float(ends[end]), float(stop)]}))
    if not runs:
        return {"closed_ms": 0., "release": 0.}, {}
    _, values, windows = max(runs, key=lambda run: run[0])
    return values, windows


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

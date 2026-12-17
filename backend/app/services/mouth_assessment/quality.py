"""Streaming quality checks. Coverage describes tracking, not pronunciation."""
from collections import Counter

from .features import BLENDSHAPES

MIN_COVERAGE = .90


class ClipQuality:
    def __init__(self):
        self.statuses = Counter()
        self.missing = Counter()
        self.incomplete = 0
        self.last_ms = None
        self.last_step = 0
        self.gap_start = None
        self.longest_gap = 0

    def add(self, row):
        time = row["relative_ms"]
        if self.last_ms is not None:
            if time < self.last_ms:
                raise ValueError("Out-of-order video timestamps")
            if time > self.last_ms:
                self.last_step = time - self.last_ms
        self.last_ms = time
        self.statuses[row["status"]] += 1
        if row["status"] != "tracked":
            if self.gap_start is None:
                self.gap_start = time
            return
        if self.gap_start is not None:
            self.longest_gap = max(self.longest_gap, time - self.gap_start)
            self.gap_start = None
        missing = set(BLENDSHAPES) - row["metrics"]["blendshapes"].keys()
        if missing:
            self.incomplete += 1
            self.missing.update(sorted(missing))

    def report(self, duration_ms=None):
        total = self.statuses.total()
        if not total:
            raise ValueError("Empty clip")
        tracked = self.statuses["tracked"]
        ratio = tracked / total
        longest = self.longest_gap
        if self.gap_start is not None:
            # Estimate the final frame duration from PTS when the clip has no declared end.
            end = duration_ms if duration_ms is not None else self.last_ms + self.last_step
            longest = max(longest, end - self.gap_start)
        warnings = []
        if ratio < MIN_COVERAGE:
            warnings.append("low_tracking_coverage")
        if self.incomplete:
            warnings.append("missing_blendshapes")
        return {
            "frame_count": total, "tracked_frames": tracked, "tracking_ratio": ratio,
            "statuses": dict(self.statuses), "longest_tracking_gap_ms": round(longest, 6),
            "frames_missing_blendshapes": self.incomplete, "missing_counts": dict(self.missing),
            "min_coverage": MIN_COVERAGE, "warnings": warnings,
        }

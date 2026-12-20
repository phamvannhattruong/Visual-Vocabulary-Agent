"""Streaming quality checks. Coverage describes tracking, not pronunciation."""
from collections import Counter

from .features import BLENDSHAPES

MIN_COVERAGE = .90
WARN_HEAD_YAW_DEG = 22.0
WARN_HEAD_PITCH_DEG = 22.0
REJECT_HEAD_YAW_DEG = 32.0
REJECT_HEAD_PITCH_DEG = 30.0
WARN_OFF_ANGLE_RATIO = 0.40
REJECT_OFF_ANGLE_RATIO = 0.60


class ClipQuality:
    def __init__(self):
        self.statuses = Counter()
        self.missing = Counter()
        self.incomplete = 0
        self.pose_frames = 0
        self.off_angle_frames = 0
        self.severe_off_angle_frames = 0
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
        pose = row["metrics"].get("head_pose")
        if isinstance(pose, dict):
            yaw = abs(float(pose.get("yaw_deg", 0.0)))
            pitch = abs(float(pose.get("pitch_deg", 0.0)))
            self.pose_frames += 1
            if yaw > WARN_HEAD_YAW_DEG or pitch > WARN_HEAD_PITCH_DEG:
                self.off_angle_frames += 1
            if yaw > REJECT_HEAD_YAW_DEG or pitch > REJECT_HEAD_PITCH_DEG:
                self.severe_off_angle_frames += 1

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
        if self.pose_frames > 0:
            if self.severe_off_angle_frames / self.pose_frames > REJECT_OFF_ANGLE_RATIO:
                warnings.append("head_turned_severe")
                warnings.append("head_turned")
            elif self.off_angle_frames / self.pose_frames > WARN_OFF_ANGLE_RATIO:
                warnings.append("head_turned")
        return {
            "frame_count": total, "tracked_frames": tracked, "tracking_ratio": ratio,
            "statuses": dict(self.statuses), "longest_tracking_gap_ms": round(longest, 6),
            "frames_missing_blendshapes": self.incomplete, "missing_counts": dict(self.missing),
            "min_coverage": MIN_COVERAGE, "warnings": warnings,
        }

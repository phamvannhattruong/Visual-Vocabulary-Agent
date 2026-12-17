"""Extract a local clip to a NEW directory compatible with analyze_mouth_dataset.py."""
import argparse
import csv
import hashlib
import json
import math
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path
from uuid import uuid4

import av
import mediapipe

ROOT = Path(__file__).resolve().parents[2]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))

from backend.app.services.mouth_assessment.quality import ClipQuality
from backend.app.services.mouth_assessment.video import DEFAULT_MODEL, MODEL_SHA256, extract_frames


def export(video, output, *, ipa="", segment_id="recording", start_ms=0, end_ms=None,
           model_path=DEFAULT_MODEL):
    if output.exists():
        raise FileExistsError(f"Choose a new output directory: {output}")
    started = time.perf_counter()
    digest = hashlib.sha256()
    with video.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    quality = ClipQuality()
    output.parent.mkdir(parents=True, exist_ok=True)
    # Publish files together only after a complete decode.
    with tempfile.TemporaryDirectory(dir=output.parent) as staging:
        folder = Path(staging) / "clip"
        folder.mkdir()
        frames = extract_frames(video, segment_id, start_ms=start_ms, end_ms=end_ms, model_path=model_path)
        with closing(frames), (folder / "mouth_frames.jsonl").open("w", encoding="utf-8") as dest:
            for row in frames:
                quality.add(row)
                dest.write(json.dumps(row, allow_nan=False) + "\n")
        if end_ms is None:
            end_ms = start_ms + math.ceil(quality.last_ms + max(1, quality.last_step))
        stats = quality.report(min(end_ms - start_ms, quality.last_ms + max(1, quality.last_step)))
        segment = {
            "segment_id": segment_id, "source_id": digest.hexdigest(), "speaker_id": "",
            "ipa": ipa, "word": "", "start_ms": start_ms, "end_ms": end_ms,
            "frame_count": stats["frame_count"], "tracked_frames": stats["tracked_frames"],
        }
        with (folder / "segments.csv").open("w", encoding="utf-8-sig", newline="") as dest:
            writer = csv.DictWriter(dest, fieldnames=segment.keys())
            writer.writeheader()
            writer.writerow(segment)
        report = {
            "schema_version": 1, **segment, **stats, "model_sha256": MODEL_SHA256,
            "mediapipe_version": mediapipe.__version__, "pyav_version": av.__version__,
            "elapsed_seconds": round(time.perf_counter() - started, 3),
        }
        (folder / "quality_report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        folder.rename(output)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--output", type=Path, default=ROOT / "training/data/collected/mouth_trials" / uuid4().hex)
    parser.add_argument("--ipa", default="", help="Optional IPA label, e.g. /iː/")
    parser.add_argument("--segment-id", default="recording")
    parser.add_argument("--start-ms", type=int, default=0)
    parser.add_argument("--end-ms", type=int)
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    args = parser.parse_args()
    try:
        report = export(args.video, args.output, ipa=args.ipa.strip().strip("/"),
                        segment_id=args.segment_id, start_ms=args.start_ms,
                        end_ms=args.end_ms, model_path=args.model)
    except (ValueError, OSError, RuntimeError) as exc:
        parser.error(str(exc))
    print(f"{report['tracked_frames']}/{report['frame_count']} frames tracked. Output: {args.output}")
    for warning in report["warnings"]:
        print(f"Warning: {warning}")


if __name__ == "__main__":
    main()

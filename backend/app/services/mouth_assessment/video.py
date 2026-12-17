"""Stream one sequence at a time. Keep video PTS separate from detector time."""
import hashlib
import math
from pathlib import Path

import av
import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import BaseOptions
from mediapipe.tasks.python.vision import FaceLandmarker, FaceLandmarkerOptions, RunningMode

from .features import mouth_measurements

MODEL_SHA256 = "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff"
DEFAULT_MODEL = Path(__file__).resolve().parents[4] / "training/data/collected/mouth_dataset/face_landmarker.task"


class ExtractionError(ValueError):
    """Clip-level failure, separate from a valid frame without a face."""


def detector_options(model_path=DEFAULT_MODEL):
    if not model_path.is_file():
        raise ExtractionError(f"Missing Face Landmarker model: {model_path}")
    if hashlib.sha256(model_path.read_bytes()).hexdigest() != MODEL_SHA256:
        raise ExtractionError("Face Landmarker model SHA-256 mismatch")
    return FaceLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(model_path)),
        running_mode=RunningMode.VIDEO,
        num_faces=2,
        output_face_blendshapes=True,
    )


def video_origin(container, stream):
    if container.start_time is not None:
        return container.start_time / av.time_base
    return float((stream.start_time or 0) * stream.time_base)


def measure_frame(frame, detector, detector_ms):
    rotation = getattr(frame, "rotation", 0) % 360
    width, height = frame.width, frame.height
    if rotation in (90, 270):
        width, height = height, width
    if frame.is_corrupt:
        return width, height, {"status": "corrupt_frame", "landmarks": None, "metrics": None}
    pixels = frame.to_ndarray(format="rgb24")
    if rotation in (90, 180, 270):
        pixels = np.ascontiguousarray(np.rot90(pixels, rotation // 90))
    image = mp.Image(image_format=mp.ImageFormat.SRGB, data=pixels)
    result = detector.detect_for_video(image, detector_ms)
    return width, height, mouth_measurements(result, width, height)


def segment_frames(container, stream, origin, segment_id, options, start_ms=0, end_ms=None, *, seek=True):
    if start_ms < 0 or (end_ms is not None and end_ms <= start_ms):
        raise ExtractionError("Invalid segment interval")
    if seek:
        absolute_start = origin + start_ms / 1000
        container.seek(math.floor(absolute_start / stream.time_base), stream=stream, backward=True)
    previous_ms = -1
    with FaceLandmarker.create_from_options(options) as detector:
        for frame in container.decode(stream):
            if frame.time is None:
                raise ExtractionError("Video frame has no presentation timestamp")
            timestamp_ms = round((frame.time - origin) * 1000, 6)
            if timestamp_ms < start_ms:
                continue
            if end_ms is not None and timestamp_ms >= end_ms:
                break
            relative_ms = round(timestamp_ms - start_ms, 6)
            detector_ms = max(round(relative_ms), previous_ms + 1)
            previous_ms = detector_ms
            width, height, measurements = measure_frame(frame, detector, detector_ms)
            yield {
                "segment_id": segment_id,
                "timestamp_ms": timestamp_ms,
                "relative_ms": relative_ms,
                "width": width,
                "height": height,
                **measurements,
            }


def extract_frames(path, segment_id, *, start_ms=0, end_ms=None, model_path=DEFAULT_MODEL):
    """Yield rows for a whole recording or a half-open interval in milliseconds."""
    options = detector_options(Path(model_path))
    try:
        with av.open(str(path), mode="r") as container:
            if not container.streams.video:
                raise ExtractionError("No video stream")
            stream = container.streams.video[0]
            rows = segment_frames(container, stream, video_origin(container, stream),
                                  segment_id, options, start_ms, end_ms, seek=start_ms > 0)
            count = 0
            decoded = False
            for row in rows:
                count += 1
                decoded |= row['status'] != 'corrupt_frame'
                yield row
            if not count:
                raise ExtractionError("No video frames in the selected interval")
            if not decoded:
                raise ExtractionError("All video frames are corrupt")
    except av.FFmpegError as exc:
        raise ExtractionError(f"Cannot decode video: {exc}") from exc

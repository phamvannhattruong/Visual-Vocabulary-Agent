"""Stream one sequence at a time. Keep video PTS separate from detector time."""
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import math
import os
from queue import Empty, Full, LifoQueue
import tempfile
from threading import Lock
from urllib.request import urlopen
from pathlib import Path

import av
import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import BaseOptions
from mediapipe.tasks.python.vision import FaceLandmarker, FaceLandmarkerOptions, RunningMode

from .features import MODEL_SHA256, mouth_measurements

DEFAULT_MODEL = Path(__file__).resolve().parents[4] / "training/data/collected/mouth_dataset/face_landmarker.task"


MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker"
    "/float16/1/face_landmarker.task"
)
MODEL_LOCK = Lock()
_VERIFIED_MODELS: dict[Path, tuple[int, int]] = {}


def verify_model_sha256(model_path: Path) -> bool:
    """Verify model SHA-256 once per unchanged (path, mtime_ns, size)."""
    if not model_path.is_file():
        return False
    resolved = model_path.resolve()
    stat = resolved.stat()
    fingerprint = (stat.st_mtime_ns, stat.st_size)
    with MODEL_LOCK:
        if _VERIFIED_MODELS.get(resolved) == fingerprint:
            return True
    digest = hashlib.sha256(resolved.read_bytes()).hexdigest()
    if digest != MODEL_SHA256:
        return False
    with MODEL_LOCK:
        _VERIFIED_MODELS[resolved] = fingerprint
    return True


def clear_model_verification_cache() -> None:
    """Clear cached SHA-256 verification entries (primarily for tests)."""
    with MODEL_LOCK:
        _VERIFIED_MODELS.clear()


def model_file() -> Path:
    if verify_model_sha256(DEFAULT_MODEL):
        return DEFAULT_MODEL
    with MODEL_LOCK:
        if verify_model_sha256(DEFAULT_MODEL):
            return DEFAULT_MODEL
        DEFAULT_MODEL.parent.mkdir(parents=True, exist_ok=True)
        with urlopen(MODEL_URL, timeout=45) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != MODEL_SHA256:
            raise ValueError("Tệp mô hình tải về không khớp mã SHA-256.")
        with tempfile.NamedTemporaryFile(dir=DEFAULT_MODEL.parent, delete=False) as handle:
            temporary_path = Path(handle.name)
            handle.write(data)
        try:
            os.replace(temporary_path, DEFAULT_MODEL)
        finally:
            temporary_path.unlink(missing_ok=True)
        stat = DEFAULT_MODEL.resolve().stat()
        _VERIFIED_MODELS[DEFAULT_MODEL.resolve()] = (stat.st_mtime_ns, stat.st_size)
        return DEFAULT_MODEL


class ExtractionError(ValueError):
    """Clip-level failure, separate from a valid frame without a face."""


def detector_options(model_path=DEFAULT_MODEL):
    path = Path(model_path)
    if not path.is_file():
        raise ExtractionError(f"Missing Face Landmarker model: {path}")
    if not verify_model_sha256(path):
        raise ExtractionError("Face Landmarker model SHA-256 mismatch")
    return FaceLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(path)),
        running_mode=RunningMode.VIDEO,
        num_faces=2,
        output_face_blendshapes=True,
        output_facial_transformation_matrixes=True,
    )


@dataclass
class LandmarkerSlot:
    """Reusable MediaPipe FaceLandmarker instance with monotonic clock tracking."""

    detector: FaceLandmarker
    model_path: Path
    last_detector_ms: int = 0

    def close(self) -> None:
        try:
            self.detector.close()
        except Exception:
            pass


class LandmarkerPool:
    """Bounded thread-safe pool of MediaPipe FaceLandmarker instances."""

    def __init__(self, max_size: int = 2) -> None:
        self.max_size = max(1, int(max_size))
        self._pool: LifoQueue[LandmarkerSlot] = LifoQueue(maxsize=self.max_size)

    @contextmanager
    def acquire(self, model_path: Path = DEFAULT_MODEL):
        resolved = Path(model_path).resolve()
        slot: LandmarkerSlot | None = None
        while True:
            try:
                candidate = self._pool.get_nowait()
            except Empty:
                break
            if candidate.model_path == resolved:
                slot = candidate
                break
            candidate.close()

        if slot is None:
            options = detector_options(resolved)
            slot = LandmarkerSlot(
                detector=FaceLandmarker.create_from_options(options),
                model_path=resolved,
                last_detector_ms=0,
            )

        healthy = True
        try:
            yield slot
        except Exception:
            healthy = False
            slot.close()
            raise
        finally:
            if healthy:
                try:
                    self._pool.put_nowait(slot)
                except Full:
                    slot.close()

    def clear(self) -> None:
        while True:
            try:
                slot = self._pool.get_nowait()
            except Empty:
                break
            slot.close()


_DEFAULT_POOL = LandmarkerPool(max_size=2)


def get_landmarker_pool() -> LandmarkerPool:
    """Return the process-wide FaceLandmarker pool."""
    return _DEFAULT_POOL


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


def _iter_segment_frames(container, stream, origin, segment_id, detector, start_ms, end_ms,
                         upload_limits, base_ms=0):
    previous_ms = -1
    for index, frame in enumerate(container.decode(stream)):
        if upload_limits:
            max_frames, max_pixels, max_ms = upload_limits
            if index >= max_frames or frame.width * frame.height > max_pixels:
                raise ExtractionError("Video exceeds frame or resolution limit")
        if frame.time is None:
            raise ExtractionError("Video frame has no presentation timestamp")
        timestamp_ms = round((frame.time - origin) * 1000, 6)
        if upload_limits and timestamp_ms > max_ms:
            raise ExtractionError("Video exceeds duration limit")
        if timestamp_ms < start_ms:
            continue
        if end_ms is not None and timestamp_ms >= end_ms:
            break
        relative_ms = round(timestamp_ms - start_ms, 6)
        local_ms = max(round(relative_ms), previous_ms + 1)
        previous_ms = local_ms
        detector_ms = base_ms + local_ms
        width, height, measurements = measure_frame(frame, detector, detector_ms)
        yield detector_ms, {
            "segment_id": segment_id,
            "timestamp_ms": timestamp_ms,
            "relative_ms": relative_ms,
            "width": width,
            "height": height,
            **measurements,
        }


def segment_frames(container, stream, origin, segment_id, options, start_ms=0, end_ms=None, *,
                   seek=True, upload_limits=None, detector_slot=None, use_pool=False):
    if start_ms < 0 or (end_ms is not None and end_ms <= start_ms):
        raise ExtractionError("Invalid segment interval")
    if seek:
        absolute_start = origin + start_ms / 1000
        container.seek(math.floor(absolute_start / stream.time_base), stream=stream, backward=True)
    if detector_slot is not None:
        base_ms = detector_slot.last_detector_ms + 10_000 if detector_slot.last_detector_ms > 0 else 0
        for detector_ms, row in _iter_segment_frames(
            container, stream, origin, segment_id, detector_slot.detector,
            start_ms, end_ms, upload_limits, base_ms=base_ms,
        ):
            detector_slot.last_detector_ms = detector_ms
            yield row
        return

    if use_pool:
        model_path = Path(options.base_options.model_asset_path)
        with get_landmarker_pool().acquire(model_path) as slot:
            base_ms = slot.last_detector_ms + 10_000 if slot.last_detector_ms > 0 else 0
            for detector_ms, row in _iter_segment_frames(
                container, stream, origin, segment_id, slot.detector,
                start_ms, end_ms, upload_limits, base_ms=base_ms,
            ):
                slot.last_detector_ms = detector_ms
                yield row
        return

    with FaceLandmarker.create_from_options(options) as detector:
        for _, row in _iter_segment_frames(
            container, stream, origin, segment_id, detector,
            start_ms, end_ms, upload_limits, base_ms=0,
        ):
            yield row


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

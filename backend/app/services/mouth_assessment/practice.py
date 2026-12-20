"""Short, request-scoped video assessments. Debug recording is opt-in."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import logging
import math
from functools import lru_cache
from threading import BoundedSemaphore
from zipfile import BadZipFile

import av
from fastapi import HTTPException, UploadFile

from .audio_fusion import fuse_audio_and_mouth, run_audio_check
from .evaluator import compare_sample
from .reference import PRACTICE_TARGETS, InsufficientInput, build, label, summarize_clip
from .rules import describe, load_rules

MAX_BYTES = 16 * 1024 * 1024
LIMITS = (480, 1920 * 1080, 12000)
slots = BoundedSemaphore(2)
_AUDIO_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="mouth-audio")
logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def references():
    return build(targets=PRACTICE_TARGETS)


@lru_cache(maxsize=1)
def feedback_rules():
    return load_rules(references())


def decode(data):
    from .video import detector_options, model_file, segment_frames, video_origin

    if data.startswith(b"\x1a\x45\xdf\xa3"):
        fmt = "matroska"
    elif data[4:8] == b"ftyp":
        fmt = "mov"
    else:
        raise HTTPException(415, "Hãy sử dụng video WebM hoặc MP4.")
    try:
        options = detector_options(model_file())
    except (OSError, ValueError) as exc:
        raise HTTPException(503, "Máy chủ chưa tải được mô hình khuôn mặt. Hãy thử lại sau.") from exc
    try:
        with av.open(io.BytesIO(data), format=fmt, options={"protocol_whitelist": "pipe"}) as container:
            if not container.streams.video:
                raise ValueError("Missing video stream")
            stream = container.streams.video[0]
            if stream.width * stream.height > LIMITS[1]:
                raise HTTPException(413, "Hãy ghi lại ở độ phân giải tối đa 1080p.")
            # Chrome can start audio before the camera. Only video PTS belong to this assessment.
            origin = (float(stream.start_time * stream.time_base) if stream.start_time is not None
                      else video_origin(container, stream))
            return list(segment_frames(container, stream, origin,
                                       "practice", options, seek=False,
                                       upload_limits=LIMITS, use_pool=True))
    except (av.FFmpegError, ValueError, OverflowError) as exc:
        raise HTTPException(422, "Không đọc được video. Hãy ghi lại một đoạn ngắn ở độ phân giải tối đa 1080p.") from exc


def assess_frames(frames, target, source_id):
    tracked = sum(f["status"] == "tracked" for f in frames)
    quality = {"tracked_frames": tracked, "frame_count": len(frames)}
    result = dict(experimental=True, target_ipa=target, predicted_ipa=None, quality=quality)
    try:
        if not tracked:
            reason = "multiple_faces" if any(f["status"] == "multiple_faces" for f in frames) else "no_face"
            raise InsufficientInput(reason)
        last = frames[-1]["timestamp_ms"]
        step = last - frames[-2]["timestamp_ms"] if len(frames) > 1 else 1
        meta = dict(quality, ipa=target, source_id=source_id, segment_id="practice", start_ms=0,
                    end_ms=math.ceil(last + max(1, step)))
        sample = summarize_clip(meta, frames)
        if "head_turned_severe" in sample["quality"]["warnings"]:
            raise InsufficientInput("head_turned")
        ref = references()
        result.update(compare_sample(sample, target, ref))
    except InsufficientInput as exc:
        return dict(result, status="insufficient_input", reasons=[str(exc)])
    except (OSError, BadZipFile, KeyError, ValueError) as exc:
        logger.exception("Mouth reference or measurements unavailable")
        raise HTTPException(503, "Không thể so sánh với mẫu. Hãy thử lại sau.") from exc
    if result["status"] == "compared":
        try:
            rules = feedback_rules()
        except (OSError, ValueError):
            result["warnings"].append("rules_unavailable")
        else:
            result["assessment"] = describe(target, result, rules)
    return result


def assess_upload(video: UploadFile, ipa: str, *, save_debug=False, example_word: str | None = None):
    target = label(ipa)
    if target not in PRACTICE_TARGETS:
        raise HTTPException(422, "Âm này chưa có đủ mẫu để đánh giá.")
    if video.size is not None and video.size > MAX_BYTES:
        raise HTTPException(413, "Video vượt quá 16 MB. Hãy ghi lại đoạn ngắn hơn.")
    if not slots.acquire(blocking=False):
        raise HTTPException(429, "Máy chủ đang bận. Hãy thử lại sau vài giây.")
    try:
        data = video.file.read(MAX_BYTES + 1)
        if not data or len(data) > MAX_BYTES:
            raise HTTPException(413 if data else 422, "Hãy gửi video có dung lượng từ 1 byte đến 16 MB.")
        audio_future = _AUDIO_EXECUTOR.submit(run_audio_check, data, target, None, example_word)
        try:
            frames = decode(data)
        except Exception:
            audio_future.cancel()
            raise
        result = assess_frames(frames, target, hashlib.sha256(data).hexdigest())
        result["audio_assessment"] = fuse_audio_and_mouth(audio_future.result(), target, result)
        if save_debug:
            from .debug import save_recording

            try:
                result["debug"] = save_recording(data, target, result)
            except (OSError, ValueError) as exc:
                logger.warning("Cannot persist mouth debug clip: %s", type(exc).__name__)
                result["debug"] = {"status": "failed"}
        return result
    finally:
        slots.release()

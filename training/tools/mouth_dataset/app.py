"""Local annotator and MediaPipe exporter for English mouth-shape samples."""

import argparse
import csv
import hashlib
import io
import json
import math
import os
import tempfile
from pathlib import Path
from threading import Lock
from urllib.request import urlopen
from zipfile import ZIP_DEFLATED, ZipFile

import av
import mediapipe as mp
import numpy as np
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from mediapipe.tasks.python import BaseOptions
from mediapipe.tasks.python.vision import FaceLandmarker, FaceLandmarkerOptions, RunningMode
from pydantic import BaseModel, Field, ValidationError, model_validator
from starlette.background import BackgroundTask
from starlette.middleware.trustedhost import TrustedHostMiddleware

HERE = Path(__file__).resolve().parent
MODEL_PATH = HERE.parents[1] / "data" / "collected" / "mouth_dataset" / "face_landmarker.task"
MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker"
    "/float16/1/face_landmarker.task"
)
MODEL_SHA256 = "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff"
MODEL_LOCK = Lock()

SOUNDS = {
    "Nguyên âm đơn": "iː ɪ e æ ʌ ɑː ɒ ɔː ʊ uː ɜː ə".split(),
    "Nguyên âm đôi": "eɪ aɪ ɔɪ aʊ əʊ ɪə eə ʊə".split(),
    "Phụ âm": "p b t d k g f v θ ð s z ʃ ʒ tʃ dʒ m n ŋ h l r j w".split(),
}
IPA_SYMBOLS = {sound for group in SOUNDS.values() for sound in group}
OUTER_LIPS = (61, 185, 40, 39, 37, 0, 267, 269, 270, 409, 291, 375, 321, 405, 314, 17, 84, 181, 91, 146)
INNER_LIPS = (78, 191, 80, 81, 82, 13, 312, 311, 310, 415, 308, 324, 318, 402, 317, 14, 87, 178, 88, 95)
BLENDSHAPES = ("jawOpen", "mouthClose", "mouthPucker", "mouthFunnel", "mouthStretchLeft", "mouthStretchRight")
CSV_COLUMNS = (
    "segment_id", "source_id", "speaker_id", "ipa", "word",
    "start_ms", "end_ms", "frame_count", "tracked_frames",
)

app = FastAPI(title="Bộ tạo dữ liệu khẩu hình")
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])
app.mount("/assets", StaticFiles(directory=HERE / "web" / "assets"), name="assets")


class Segment(BaseModel):
    segment_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    speaker_id: str = Field(max_length=100)
    ipa: str
    word: str = Field(default="", max_length=100)
    start_ms: int = Field(ge=0, strict=True)
    end_ms: int = Field(gt=0, strict=True)

    @model_validator(mode="after")
    def validate_segment(self):
        if not self.speaker_id.strip():
            raise ValueError("Hãy nhập mã người nói.")
        if self.ipa not in IPA_SYMBOLS:
            raise ValueError("Âm IPA không có trong danh sách.")
        if self.end_ms <= self.start_ms:
            raise ValueError("Mốc kết thúc phải sau mốc bắt đầu.")
        return self


class Annotation(BaseModel):
    segments: list[Segment] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_segments(self):
        if len({segment.segment_id for segment in self.segments}) != len(self.segments):
            raise ValueError("Mã đoạn bị trùng.")
        return self


def model_file() -> Path:
    with MODEL_LOCK:
        if MODEL_PATH.is_file() and hashlib.sha256(MODEL_PATH.read_bytes()).hexdigest() == MODEL_SHA256:
            return MODEL_PATH
        MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
        with urlopen(MODEL_URL, timeout=45) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != MODEL_SHA256:
            raise ValueError("Tệp mô hình tải về không khớp mã SHA-256.")
        with tempfile.NamedTemporaryFile(dir=MODEL_PATH.parent, delete=False) as handle:
            temporary_path = Path(handle.name)
            handle.write(data)
        try:
            os.replace(temporary_path, MODEL_PATH)
        finally:
            temporary_path.unlink(missing_ok=True)
        return MODEL_PATH


def mouth_measurements(result, width: int, height: int) -> dict:
    if len(result.face_landmarks) != 1:
        status = "multiple_faces" if result.face_landmarks else "no_face"
        return {"status": status, "landmarks": None, "metrics": None}

    points = result.face_landmarks[0]

    def distance(left: int, right: int) -> float:
        dx = (points[left].x - points[right].x) * width
        dy = (points[left].y - points[right].y) * height
        return math.hypot(dx, dy)

    eye_span = distance(33, 263)
    if not math.isfinite(eye_span) or eye_span <= 0:
        return {"status": "invalid_landmarks", "landmarks": None, "metrics": None}

    width_px = distance(61, 291)
    opening_px = distance(13, 14)
    blendshapes = result.face_blendshapes[0] if result.face_blendshapes else []
    return {
        "status": "tracked",
        "landmarks": {
            str(index): [round(points[index].x, 6), round(points[index].y, 6)]
            for index in OUTER_LIPS + INNER_LIPS
        },
        "metrics": {
            "eye_span_px": round(eye_span, 4),
            "mouth_width_ratio": round(width_px / eye_span, 6),
            "mouth_opening_ratio": round(opening_px / eye_span, 6),
            "mouth_aspect_ratio": round(opening_px / width_px, 6) if width_px else None,
            "blendshapes": {
                item.category_name: round(item.score, 6)
                for item in blendshapes if item.category_name in BLENDSHAPES
            },
        },
    }


def segment_frames(container, stream, origin: float, segment: Segment, options):
    # Seek in the video's time base, then use actual presentation timestamps to cut.
    absolute_start = origin + segment.start_ms / 1000
    container.seek(math.floor(absolute_start / stream.time_base), stream=stream, backward=True)
    previous_ms = -1
    with FaceLandmarker.create_from_options(options) as landmarker:
        for frame in container.decode(stream):
            if frame.time is None:
                continue
            timestamp_ms = round((frame.time - origin) * 1000, 6)
            if timestamp_ms < segment.start_ms:
                continue
            if timestamp_ms >= segment.end_ms:
                break
            # MediaPipe requires strictly increasing integer timestamps.
            detector_ms = max(round(timestamp_ms - segment.start_ms), previous_ms + 1)
            previous_ms = detector_ms
            pixels = frame.to_ndarray(format="rgb24")
            rotation = frame.rotation % 360
            if rotation in (90, 180, 270):
                pixels = np.ascontiguousarray(np.rot90(pixels, rotation // 90))
            height, width = pixels.shape[:2]
            if frame.is_corrupt:
                measurements = {"status": "corrupt_frame", "landmarks": None, "metrics": None}
            else:
                image = mp.Image(image_format=mp.ImageFormat.SRGB, data=pixels)
                result = landmarker.detect_for_video(image, detector_ms)
                measurements = mouth_measurements(result, width, height)
            yield {
                "segment_id": segment.segment_id,
                "timestamp_ms": timestamp_ms,
                "relative_ms": round(timestamp_ms - segment.start_ms, 6),
                "width": width,
                "height": height,
                **measurements,
            }


def write_dataset(archive_file, video_file, annotation: Annotation, options) -> tuple[int, int]:
    digest = hashlib.sha256()
    for block in iter(lambda: video_file.read(1024 * 1024), b""):
        digest.update(block)
    source_id = digest.hexdigest()
    video_file.seek(0)
    rows = []
    tracked_total = 0
    with av.open(video_file, mode="r") as container, ZipFile(archive_file, "w", ZIP_DEFLATED) as archive:
        if not container.streams.video:
            raise ValueError("Tệp đã chọn không có luồng video.")
        stream = container.streams.video[0]
        if container.start_time is not None:
            origin = container.start_time / av.time_base
        else:
            origin = float((stream.start_time or 0) * stream.time_base)
        with archive.open("mouth_frames.jsonl", "w") as member:
            for segment in annotation.segments:
                frame_count = tracked_count = 0
                for row in segment_frames(container, stream, origin, segment, options):
                    frame_count += 1
                    tracked_count += row["status"] == "tracked"
                    member.write((json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8"))
                tracked_total += tracked_count
                rows.append({
                    **segment.model_dump(), "source_id": source_id,
                    "frame_count": frame_count, "tracked_frames": tracked_count,
                })
        with archive.open("segments.csv", "w") as member, io.TextIOWrapper(
            member, encoding="utf-8-sig", newline=""
        ) as csv_file:
            writer = csv.DictWriter(csv_file, fieldnames=CSV_COLUMNS)
            writer.writeheader()
            writer.writerows(rows)
    return tracked_total, sum(row["tracked_frames"] == 0 for row in rows)


@app.get("/")
def index():
    return FileResponse(HERE / "web" / "index.html")


@app.get("/api/sounds")
def sounds():
    return SOUNDS


@app.post("/api/export")
def export_dataset(video: UploadFile = File(...), annotations: str = Form(...)):
    try:
        annotation = Annotation.model_validate_json(annotations)
    except ValidationError as exc:
        raise HTTPException(422, exc.errors()[0]["msg"]) from exc

    try:
        options = FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(model_file())),
            running_mode=RunningMode.VIDEO,
            num_faces=2,
            output_face_blendshapes=True,
        )
    except (OSError, ValueError) as exc:
        raise HTTPException(503, "Chưa tải được MediaPipe. Hãy kiểm tra mạng rồi xuất lại.") from exc

    archive = tempfile.TemporaryFile()
    try:
        tracked, empty = write_dataset(archive, video.file, annotation, options)
    except (av.FFmpegError, ValueError) as exc:
        archive.close()
        raise HTTPException(422, f"Không thể trích video. {exc}") from exc
    except BaseException:
        archive.close()
        raise

    archive.seek(0)
    return StreamingResponse(
        iter(lambda: archive.read(64 * 1024), b""),
        media_type="application/zip",
        background=BackgroundTask(archive.close),
        headers={
            "Content-Disposition": 'attachment; filename="mouth_dataset.zip"',
            "X-Tracked-Frames": str(tracked),
            "X-Empty-Segments": str(empty),
        },
    )


if __name__ == "__main__":
    import uvicorn

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()
    uvicorn.run(app, host="127.0.0.1", port=args.port)

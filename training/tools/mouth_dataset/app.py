"""Local annotator and MediaPipe exporter for English mouth-shape samples."""

import argparse
import csv
import hashlib
import io
import json
import os
import sys
import tempfile
from pathlib import Path
from threading import Lock
from urllib.request import urlopen
from zipfile import ZIP_DEFLATED, ZipFile

import av
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError, model_validator
from starlette.background import BackgroundTask
from starlette.middleware.trustedhost import TrustedHostMiddleware

HERE = Path(__file__).resolve().parent
if __package__ in (None, ""):
    sys.path.insert(0, str(HERE.parents[2]))

from backend.app.services.mouth_assessment.video import (
    DEFAULT_MODEL, MODEL_SHA256, detector_options, segment_frames, video_origin,
)

MODEL_PATH = DEFAULT_MODEL
MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker"
    "/float16/1/face_landmarker.task"
)
MODEL_LOCK = Lock()

SOUNDS = {
    "Nguyên âm đơn": "iː ɪ e æ ʌ ɑː ɒ ɔː ʊ uː ɜː ə".split(),
    "Nguyên âm đôi": "eɪ aɪ ɔɪ aʊ əʊ ɪə eə ʊə".split(),
    "Phụ âm": "p b t d k g f v θ ð s z ʃ ʒ tʃ dʒ m n ŋ h l r j w".split(),
}
IPA_SYMBOLS = {sound for group in SOUNDS.values() for sound in group}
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
        origin = video_origin(container, stream)
        with archive.open("mouth_frames.jsonl", "w") as member:
            for segment in annotation.segments:
                frame_count = tracked_count = 0
                for row in segment_frames(
                    container, stream, origin, segment.segment_id, options, segment.start_ms, segment.end_ms
                ):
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
        options = detector_options(model_file())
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

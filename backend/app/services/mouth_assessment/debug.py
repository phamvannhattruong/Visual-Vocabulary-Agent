"""Opt-in, loopback-only reproductions, outside all public mounts."""
import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from uuid import uuid4

from backend.app.core.settings import PROJECT_ROOT
from .reference import PRACTICE_TARGETS

DEBUG_ROOT = PROJECT_ROOT / ".vva" / "mouth-debug"
MAX_RECORDINGS = 100
_lock = Lock()


def debug_enabled(request):
    return (os.getenv("MOUTH_DEBUG", "1") == "1"
            and request.client is not None
            and request.client.host in {"127.0.0.1", "::1"}
            and request.url.hostname in {"127.0.0.1", "::1", "localhost"})


def save_recording(data, ipa, result):
    """Publish video and metadata together. Never use the client's filename."""
    if ipa not in PRACTICE_TARGETS:
        raise ValueError("Unknown practice target")
    now = datetime.now(timezone.utc)
    identifier = f"{now:%Y%m%dT%H%M%SZ}_{ipa}_{uuid4().hex[:10]}"
    extension = "mp4" if data[4:8] == b"ftyp" else "webm"
    filename = f"{ipa}.{extension}"
    report = dict(id=identifier, saved_at_utc=now.isoformat(), target_ipa=ipa,
                  video=filename, sha256=hashlib.sha256(data).hexdigest(), assessment=result)
    with _lock:
        DEBUG_ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
        if sum(1 for item in DEBUG_ROOT.iterdir() if item.is_dir()) >= MAX_RECORDINGS:
            return {"status": "full"}
        with tempfile.TemporaryDirectory(dir=DEBUG_ROOT) as tmp:
            bundle = Path(tmp) / "bundle"
            bundle.mkdir(mode=0o700)
            (bundle / filename).write_bytes(data)
            (bundle / "assessment.json").write_text(
                json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2), encoding="utf-8")
            bundle.rename(DEBUG_ROOT / identifier)
    return {"status": "saved", "id": identifier}

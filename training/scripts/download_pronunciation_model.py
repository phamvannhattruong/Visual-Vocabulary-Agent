"""Install the pinned OpenPronounce INT8 model and its vocabulary."""

from hashlib import sha256
from pathlib import Path
from shutil import copyfileobj
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

MODEL_URL = (
    "https://huggingface.co/OpenPronounce/wav2vec2-base-phones-en"
    "/resolve/2e12ec2f203c8bf6019647add921482fa593da21"
)
MODEL_FILES = {
    "vocab.json": "d732ab2456c0c017930001dc9af0b41b3b93d25b2eb9740bf9d925508d7d87d0",
    "onnx/model_int8.onnx": "52103da71501481a503681ac90c6d6fcf01e08bfeeb14d155998cbf7dc6ea811",
}
MODEL_DIR = Path(__file__).resolve().parents[2] / "backend/resources/models/openpronounce"


def matches_checksum(path: Path, checksum: str) -> bool:
    if not path.is_file():
        return False
    digest = sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest() == checksum


def install_model() -> None:
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    for source, checksum in MODEL_FILES.items():
        target = MODEL_DIR / Path(source).name
        if matches_checksum(target, checksum):
            print(f"Verified {target.name}")
            continue
        with NamedTemporaryFile(dir=MODEL_DIR, suffix=".tmp", delete=False) as file:
            temp_path = Path(file.name)
        try:
            with urlopen(f"{MODEL_URL}/{source}", timeout=60) as response, temp_path.open("wb") as file:
                copyfileobj(response, file)
            if not matches_checksum(temp_path, checksum):
                raise ValueError(f"Checksum mismatch for {target.name}")
            temp_path.replace(target)
            print(f"Installed {target.name}")
        finally:
            temp_path.unlink(missing_ok=True)


if __name__ == "__main__":
    install_model()

"""Decode English speech sounds with OpenPronounce's INT8 ONNX model."""

import io
import json
import wave
from itertools import groupby

import numpy as np

from backend.app.core.settings import MODEL_DIR, PRONUNCIATION_CPU_THREADS
from backend.app.services.model_manager import ModelUnavailableError, get_model_manager
from backend.app.utils.audio import InvalidRecording, WAV_SAMPLE_RATE

_EDGE_PADDING_SAMPLES = WAV_SAMPLE_RATE // 10  # 100 ms at either edge


class PronunciationModelUnavailable(RuntimeError):
    """The local model files have not been installed."""


class PhonemeRecognizer:
    def __init__(self) -> None:
        model_dir = MODEL_DIR / "openpronounce"
        model_path = model_dir / "model_int8.onnx"
        try:
            vocab = json.loads((model_dir / "vocab.json").read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise PronunciationModelUnavailable from exc
        if not model_path.is_file():
            raise PronunciationModelUnavailable

        self.tokens = {index: token for token, index in vocab.items()}
        if set(self.tokens) != set(range(392)) or self.tokens[0] != "<pad>":
            raise ValueError("Unexpected OpenPronounce vocabulary.")

        try:
            self.session = get_model_manager().get_onnx_session(
                "openpronounce",
                model_path,
                threads=PRONUNCIATION_CPU_THREADS,
            )
        except ModelUnavailableError as exc:
            raise PronunciationModelUnavailable from exc

    def recognize(self, wav_bytes: bytes) -> list[str]:
        with wave.open(io.BytesIO(wav_bytes), "rb") as wav:
            pcm = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2")
        if pcm.size < 400:
            raise InvalidRecording("Bản ghi quá ngắn. Hãy thu âm lại.")
        samples = pcm.astype(np.float32)
        if samples.min() == samples.max():
            raise InvalidRecording("Không nghe rõ giọng nói. Hãy thu âm lại.")
        # Give the CTC encoder context for consonants close to the recording edges.
        samples = np.pad(samples, _EDGE_PADDING_SAMPLES)
        waveform = ((samples - samples.mean()) / samples.std())[None, :]
        (logits,) = self.session.run(["logits"], {"input_values": waveform})
        if logits.ndim != 3 or logits.shape[0] != 1 or logits.shape[-1] != len(self.tokens):
            raise ValueError("Unexpected OpenPronounce output shape.")
        if not np.isfinite(logits).all():
            raise ValueError("OpenPronounce returned non-finite logits.")

        # Collapse repeats before removing blank so separate repeated phones survive.
        tokens = [self.tokens[index] for index, _ in groupby(logits[0].argmax(axis=-1))]
        phones = [token for token in tokens if token not in {"<pad>", "<s>", "</s>"}]
        if not phones or any(token in {"<unk>", "??"} for token in phones):
            raise InvalidRecording("Không nghe rõ các âm trong bản ghi. Hãy thu âm lại.")
        return phones

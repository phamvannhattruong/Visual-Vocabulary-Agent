"""Centralized lazy-loading and memory management for local CPU AI models."""

from __future__ import annotations

from collections import OrderedDict
import gc
import logging
from pathlib import Path
from threading import Lock
from typing import Any, Dict, List, Optional

from backend.app.core.settings import LLM_CPU_THREADS, MAX_LOADED_LLMS, MODEL_DIR

logger = logging.getLogger("backend.app.services.model_manager")


class ModelUnavailableError(RuntimeError):
    """Raised when a requested local model file or runtime dependency is unavailable."""


class ModelManager:
    """Thread-safe singleton manager for ONNX, GGUF LLM, Whisper, and Piper CPU models."""

    def __init__(self, max_loaded_llms: int = MAX_LOADED_LLMS) -> None:
        self._max_loaded_llms = max(1, int(max_loaded_llms))
        self._lock = Lock()
        self._onnx_sessions: Dict[str, Any] = {}
        self._llms: OrderedDict[str, Any] = OrderedDict()
        self._whispers: Dict[str, Any] = {}
        self._pipers: Dict[str, Any] = {}

    def ensure_model_file(
        self,
        local_path: Path | str,
        *,
        repo_id: Optional[str] = None,
        filename: Optional[str] = None,
    ) -> Path:
        """Return an existing local model path or download it from Hugging Face Hub if configured."""
        path = Path(local_path)
        if not path.is_absolute():
            path = MODEL_DIR / path
        if path.is_file():
            return path

        if not repo_id or not filename:
            raise ModelUnavailableError(f"Model file not found: {path}")

        try:
            from huggingface_hub import hf_hub_download
        except ImportError as exc:
            raise ModelUnavailableError("huggingface_hub is not installed.") from exc

        path.parent.mkdir(parents=True, exist_ok=True)
        logger.info("Downloading model %s/%s into %s", repo_id, filename, path.parent)
        downloaded = hf_hub_download(
            repo_id=repo_id,
            filename=filename,
            local_dir=str(path.parent),
        )
        return Path(downloaded)

    def get_onnx_session(
        self,
        key: str,
        model_path: Path | str,
        *,
        threads: int = 2,
        providers: Optional[List[str]] = None,
    ) -> Any:
        """Lazily load and cache an ONNX Runtime InferenceSession on CPU."""
        path = Path(model_path)
        if not path.is_absolute():
            path = MODEL_DIR / path
        if not path.is_file():
            raise ModelUnavailableError(f"ONNX model not found: {path}")

        with self._lock:
            if key in self._onnx_sessions:
                return self._onnx_sessions[key]

            try:
                import onnxruntime as ort
            except ImportError as exc:
                raise ModelUnavailableError("onnxruntime is not installed.") from exc

            options = ort.SessionOptions()
            options.intra_op_num_threads = max(1, int(threads))
            session = ort.InferenceSession(
                str(path),
                options,
                providers=providers or ["CPUExecutionProvider"],
            )
            self._onnx_sessions[key] = session
            logger.info("Loaded ONNX model '%s' from %s", key, path.name)
            return session

    def get_llama_model(
        self,
        key: str,
        model_path: Path | str,
        *,
        n_ctx: int = 2048,
        n_threads: int = LLM_CPU_THREADS,
        repo_id: Optional[str] = None,
        filename: Optional[str] = None,
    ) -> Any:
        """Lazily load a GGUF LLM with LRU eviction so peak RAM stays bounded."""
        resolved = self.ensure_model_file(model_path, repo_id=repo_id, filename=filename)

        with self._lock:
            if key in self._llms:
                self._llms.move_to_end(key)
                return self._llms[key]

            try:
                from llama_cpp import Llama
            except ImportError as exc:
                raise ModelUnavailableError("llama-cpp-python is not installed.") from exc

            while len(self._llms) >= self._max_loaded_llms:
                evicted_key, evicted_model = self._llms.popitem(last=False)
                logger.info("Evicting LLM '%s' from RAM to stay within limit (%d)", evicted_key, self._max_loaded_llms)
                del evicted_model
                gc.collect()

            llm = Llama(
                model_path=str(resolved),
                n_ctx=n_ctx,
                n_threads=max(1, int(n_threads)),
                verbose=False,
            )
            self._llms[key] = llm
            logger.info("Loaded GGUF LLM '%s' from %s", key, resolved.name)
            return llm

    def get_whisper_model(
        self,
        key: str,
        model_size: str = "tiny.en",
        *,
        cpu_threads: int = 2,
        compute_type: str = "int8",
    ) -> Any:
        """Lazily load a faster-whisper CPU model for ASR fallback."""
        with self._lock:
            if key in self._whispers:
                return self._whispers[key]

            try:
                from faster_whisper import WhisperModel
            except ImportError as exc:
                raise ModelUnavailableError("faster-whisper is not installed.") from exc

            model = WhisperModel(
                model_size,
                device="cpu",
                compute_type=compute_type,
                cpu_threads=max(1, int(cpu_threads)),
                download_root=str(MODEL_DIR / "whisper"),
            )
            self._whispers[key] = model
            logger.info("Loaded faster-whisper '%s' (%s, %s)", key, model_size, compute_type)
            return model

    def get_piper_voice(self, key: str, model_path: Path | str) -> Any:
        """Lazily load a Piper TTS voice model for offline CPU speech synthesis."""
        path = Path(model_path)
        if not path.is_absolute():
            path = MODEL_DIR / path
        if not path.is_file():
            raise ModelUnavailableError(f"Piper voice model not found: {path}")

        with self._lock:
            if key in self._pipers:
                return self._pipers[key]

            try:
                from piper.voice import PiperVoice
            except ImportError as exc:
                raise ModelUnavailableError("piper-tts is not installed.") from exc

            voice = PiperVoice.load(str(path))
            self._pipers[key] = voice
            logger.info("Loaded Piper TTS voice '%s' from %s", key, path.name)
            return voice

    def unload_model(self, key: str) -> bool:
        """Explicitly unload a cached model by key and reclaim memory."""
        removed = False
        with self._lock:
            for pool in (self._onnx_sessions, self._llms, self._whispers, self._pipers):
                if key in pool:
                    obj = pool.pop(key)
                    del obj
                    removed = True
        if removed:
            gc.collect()
        return removed

    def clear_all(self) -> None:
        """Release all cached models from memory."""
        with self._lock:
            self._onnx_sessions.clear()
            self._llms.clear()
            self._whispers.clear()
            self._pipers.clear()
        gc.collect()

    def get_status(self) -> Dict[str, Any]:
        """Return currently loaded model keys grouped by runtime type."""
        with self._lock:
            return {
                "max_loaded_llms": self._max_loaded_llms,
                "onnx": list(self._onnx_sessions.keys()),
                "llms": list(self._llms.keys()),
                "whispers": list(self._whispers.keys()),
                "pipers": list(self._pipers.keys()),
            }


_default_manager: Optional[ModelManager] = None
_manager_lock = Lock()


def get_model_manager() -> ModelManager:
    """Return the process-wide ModelManager singleton."""
    global _default_manager
    with _manager_lock:
        if _default_manager is None:
            _default_manager = ModelManager()
        return _default_manager


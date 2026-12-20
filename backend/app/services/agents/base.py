import logging
import os
from typing import Any, Dict, Generator, Iterable, List, Optional, Tuple

from google import genai
from google.genai import types
from langchain_google_genai import ChatGoogleGenerativeAI

from backend.app.core.settings import (
    AI_RUNTIME_MODE,
    API_KEY_GEMINI,
    DEFAULT_GEMINI_MODEL,
    HF_TOKEN,
    LLM_CPU_THREADS,
)
from backend.app.services.model_manager import ModelUnavailableError, get_model_manager

logger = logging.getLogger("backend.app.services.agents.base")


class Agent:
    def __init__(self, model: str = DEFAULT_GEMINI_MODEL):
        self.api_key = API_KEY_GEMINI or os.getenv("API_KEY_GEMINI")
        self.model_name = model
        self.hf_token = HF_TOKEN or os.getenv("HF_TOKEN")
        self.model_id = ""
        self.runtime_mode = os.getenv("AI_RUNTIME_MODE", AI_RUNTIME_MODE).strip().lower()

        self.gemini = None
        self.native_client = None

        if self.api_key:
            self.gemini = ChatGoogleGenerativeAI(
                model=self.model_name,
                api_key=self.api_key,
                temperature=0.7,
            )
            self.native_client = genai.Client(api_key=self.api_key)
        elif self.runtime_mode == "cloud_api":
            raise ValueError("Không tìm thấy API Key của Gemini.")

    def _load_local_llm(
        self,
        model_candidates: Iterable[Tuple[str, str, Optional[str], Optional[str]]],
    ) -> Tuple[str, Any]:
        """Try loading the first available GGUF LLM from candidates via ModelManager."""
        manager = get_model_manager()
        last_error: Optional[Exception] = None
        for key, path, repo_id, filename in model_candidates:
            try:
                llm = manager.get_llama_model(
                    key,
                    path,
                    n_threads=LLM_CPU_THREADS,
                    repo_id=repo_id,
                    filename=filename,
                )
                return key, llm
            except Exception as exc:
                last_error = exc
                logger.info("Local LLM candidate '%s' unavailable: %s", key, exc)
                continue
        if last_error:
            raise ModelUnavailableError(str(last_error)) from last_error
        raise ModelUnavailableError("No local LLM candidates provided.")

    def generate_local_chat(
        self,
        messages: List[Dict[str, str]],
        *,
        model_candidates: Iterable[Tuple[str, str, Optional[str], Optional[str]]],
        max_tokens: int = 768,
        temperature: float = 0.7,
    ) -> str:
        """Generate a complete reply using a local CPU GGUF model via llama-cpp-python."""
        _, llm = self._load_local_llm(model_candidates)
        result = llm.create_chat_completion(
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
        )
        choices = result.get("choices") or []
        if not choices:
            return ""
        return (choices[0].get("message") or {}).get("content", "") or ""

    def stream_local_chat(
        self,
        messages: List[Dict[str, str]],
        *,
        model_candidates: Iterable[Tuple[str, str, Optional[str], Optional[str]]],
        max_tokens: int = 256,
        temperature: float = 0.7,
    ) -> Generator[Tuple[str, str], None, None]:
        """Stream `(model_key, text_chunk)` tuples from a local CPU GGUF model."""
        key, llm = self._load_local_llm(model_candidates)
        stream = llm.create_chat_completion(
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
            stream=True,
        )
        for chunk in stream:
            choices = chunk.get("choices") or []
            if not choices:
                continue
            delta = (choices[0].get("delta") or {}).get("content")
            if delta:
                yield key, delta

    def generate_response(self, contents, **kwargs) -> str:
        """
        Hàm helper sinh nội dung hỗ trợ text và các dữ liệu multi-modal dạng bytes
        """
        processed_contents = []

        # 1. Nếu contents là một danh sách (Ví dụ: [Prompt_Text, Audio_Dict/Bytes])
        if isinstance(contents, list):
            for item in contents:
                # Nếu phần tử là một Dictionary chứa dữ liệu thô (ví dụ: file audio từ Frontend gửi lên)
                if isinstance(item, dict) and "data" in item and "mime_type" in item:
                    # Chuyển đổi một cách tường minh sang đối tượng Part chuẩn của Google GenAI SDK
                    part = types.Part.from_bytes(
                        data=item["data"],
                        mime_type=item["mime_type"]
                    )
                    processed_contents.append(part)
                else:
                    processed_contents.append(item)
        else:
            processed_contents = contents

        # 2. Thực hiện gọi API với danh sách candidate models tự động chuyển đổi khi lỗi quota (429) hoặc model không khả dụng (404)
        candidate_models = []
        preferred_models = ["gemini-3.5-flash", "gemini-3.5-flash-lite", self.model_name]
        for m in preferred_models:
            if m and m not in candidate_models:
                candidate_models.append(m)

        if self.native_client is None:
            raise RuntimeError("Gemini client is not configured (missing API_KEY_GEMINI).")

        last_error = None
        for m in candidate_models:
            try:
                response = self.native_client.models.generate_content(
                    model=m,
                    contents=processed_contents,
                    **kwargs
                )
                if response and hasattr(response, "text") and response.text:
                    self.model_name = m  # stick to working model
                    return response.text
            except Exception as e:
                last_error = e
                continue

        if last_error:
            raise last_error
        return ""

    def stream_response(self, contents, **kwargs):
        """
        Sinh nội dung dạng stream thời gian thực (Server-Sent Events / Generator)
        """
        processed_contents = []
        if isinstance(contents, list):
            for item in contents:
                if isinstance(item, dict) and "data" in item and "mime_type" in item:
                    part = types.Part.from_bytes(
                        data=item["data"],
                        mime_type=item["mime_type"]
                    )
                    processed_contents.append(part)
                else:
                    processed_contents.append(item)
        else:
            processed_contents = contents

        if self.native_client is None:
            raise RuntimeError("Gemini client is not configured (missing API_KEY_GEMINI).")

        response_stream = self.native_client.models.generate_content_stream(
            model=self.model_name,
            contents=processed_contents,
            **kwargs
        )
        for chunk in response_stream:
            if chunk.text:
                yield chunk.text

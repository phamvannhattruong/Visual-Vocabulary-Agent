"""
Conversational AI Tutor Agent using Hugging Face Space (Zero local model download).
Eliminates heavy 5GB GGUF downloads to save disk, memory, and launch time.
"""
import os
import re
import logging
from typing import Callable, List, Dict, Generator, Optional
from dotenv import load_dotenv

from backend.app.schemas.chat import split_user_history
from backend.app.services.pronunciation_lookup import lookup_pronunciation_reply

load_dotenv()
logger = logging.getLogger("backend.app.services.agents.chat")

try:
    import spaces
except ImportError:
    class _SpacesMock:
        @staticmethod
        def GPU(func=None, **kwargs):
            if func is not None:
                return func
            return lambda fn: fn
    spaces = _SpacesMock()

DEFAULT_MAX_TOKENS = 256
DEFAULT_SPACE_ID = os.getenv("HF_CHAT_SPACE_ID", "DeeplearningVN/VVA")
DEFAULT_SYSTEM_PROMPT = (
    "You are an English tutor for Vietnamese learners. Answer questions about English "
    "vocabulary, grammar, translation, or pronunciation. Start with the answer and keep it concise. "
    "Explain in Vietnamese by default. Use English for English words and examples. "
    "Do not mix in other languages unless explicitly requested. "
    "Write Markdown headings and list items on separate lines. "
    "If a pronunciation is uncertain, say so. "
    "Politely redirect unrelated questions in Vietnamese."
)

LOOP_MIN_WORDS = 16
LOOP_CONSECUTIVE_REPEATS = 8

# Quick FAQ / Greeting dictionary for instantaneous response (0ms)
QUICK_FAQ_RESPONSES = {
    "hi": "Xin chào! Tôi là Gia sư AI (AI English Tutor). Bạn muốn tìm hiểu về từ vựng, bảng phiên âm IPA hay luyện tập ngữ pháp tiếng Anh hôm nay?",
    "hello": "Hello! Rất vui được đồng hành cùng bạn trên hành trình học tiếng Anh. Bạn có câu hỏi nào về từ vựng hay phát âm cần giải đáp không?",
    "xin chào": "Xin chào bạn! Tôi là Gia sư AI hỗ trợ học tiếng Anh. Hãy đặt câu hỏi về từ vựng, ngữ pháp hoặc phát âm để chúng ta cùng luyện tập nhé!",
    "chào bạn": "Chào bạn! Hôm nay bạn muốn luyện phát âm âm nào hay muốn học từ vựng theo chủ đề gì?",
    "bạn là ai": "Tôi là Gia sư AI của Visual Vocabulary Agent, được xây dựng để hỗ trợ bạn học từ vựng qua hình ảnh, sửa phát âm IPA và luyện giao tiếp tiếng Anh.",
    "who are you": "I am your AI English Tutor from Visual Vocabulary Agent, here to help you master pronunciation, vocabulary, and grammar effectively!"
}

EMPTY_REPLY = "Tôi có thể giúp gì cho bạn về học tiếng Anh hôm nay?"
UNAVAILABLE_REPLY = "Hiện tại dịch vụ Chatbot đang bận. Vui lòng thử lại sau."


def get_faq_response(message: str, history: list[dict[str, str]]) -> str | None:
    if history:
        return None
    key = message.casefold().rstrip("?.! ")
    return QUICK_FAQ_RESPONSES.get(key)


def repetition_loop_start(text: str) -> Optional[int]:
    """Locate a sustained repeated-word loop, ignoring short normal replies."""
    words = list(re.finditer(r"\b\w+\b", text, re.UNICODE))
    if len(words) < LOOP_MIN_WORDS:
        return None

    repeated_word = ""
    repeats = 0
    run_start = 0
    for match in words:
        word = match.group().casefold()
        if word == repeated_word:
            repeats += 1
        else:
            repeated_word = word
            repeats = 1
            run_start = match.start()

        if repeats >= LOOP_CONSECUTIVE_REPEATS:
            return run_start
    return None


def truncate_repetition_loop(text: str) -> str:
    """Keep the useful portion of a reply and remove a detected token loop."""
    loop_start = repetition_loop_start(text)
    return text[:loop_start].rstrip() if loop_start is not None else text


class ChatAgent:
    """
    ChatAgent tích hợp trực tiếp với Hugging Face Space (DeeplearningVN/chatbot-english).
    Hoàn toàn KHÔNG tải file model GGUF nặng (~5GB) về máy cục bộ.
    Tiết kiệm 100% dung lượng ổ cứng, RAM và hỗ trợ triển khai tức thì lên Hugging Face Space.
    """

    def __init__(
        self,
        space_id: str = DEFAULT_SPACE_ID,
        system_prompt: str = DEFAULT_SYSTEM_PROMPT,
        repo_id: Optional[str] = None,       # Giữ tương thích ngược
        filename: Optional[str] = None,      # Giữ tương thích ngược
        n_ctx: Optional[int] = None,         # Giữ tương thích ngược
        n_gpu_layers: Optional[int] = None,  # Giữ tương thích ngược
    ):
        self.space_id = space_id or DEFAULT_SPACE_ID
        self.system_prompt = system_prompt
        logger.info(
            f"-> [ChatAgent] Khởi tạo ChatAgent kết nối Hugging Face Space: {self.space_id} "
            f"(Zero-download, không tải model cục bộ)."
        )

    def _call_hf_space(
        self,
        message: str,
        history: List[Dict[str, str]],
        max_tokens: int,
        temperature: float,
    ) -> str:
        """Thực hiện gọi API của Hugging Face Space."""
        from backend.app.services.agents.hf_space_client import call_hf_chatbot

        return call_hf_chatbot(
            message=message,
            history=history,
            system_message=self.system_prompt,
            max_tokens=max_tokens,
            temperature=temperature,
            space_id=self.space_id,
        )

    def _gemini_request(self, message, history, max_tokens, temperature):
        from google.genai import types
        from backend.app.services.agents.base import Agent

        contents = [
            types.Content(
                role="model" if turn["role"] == "assistant" else "user",
                parts=[types.Part.from_text(text=turn["content"])],
            )
            for turn in [*history, {"role": "user", "content": message}]
        ]
        model_name = os.getenv("CHAT_GEMINI_MODEL", "").strip()
        agent = Agent(model=model_name) if model_name else Agent()
        thinking_config = None
        if agent.model_name in ("gemini-2.5-flash", "gemini-2.5-flash-lite"):
            thinking_config = types.ThinkingConfig(thinking_budget=0)
        elif agent.model_name.startswith("gemini-3"):
            thinking_config = types.ThinkingConfig(thinking_level="low")
        config = types.GenerateContentConfig(
            system_instruction=self.system_prompt,
            max_output_tokens=max_tokens,
            temperature=temperature,
            thinking_config=thinking_config,
        )
        return agent, contents, config

    def _local_cpu_messages(self, message: str, history: List[Dict[str, str]]) -> List[Dict[str, str]]:
        msgs: List[Dict[str, str]] = [{"role": "system", "content": self.system_prompt}]
        for turn in history:
            role = "assistant" if turn.get("role") == "assistant" else "user"
            content = turn.get("content", "")
            if content:
                msgs.append({"role": role, "content": content})
        msgs.append({"role": "user", "content": message})
        return msgs

    def _local_cpu_candidates(self):
        from backend.app.core.settings import CHAT_FALLBACK_FILE, CHAT_GGUF_FILE, TEACHER_FALLBACK_FILE

        return [
            ("chat_primary", CHAT_GGUF_FILE, None, None),
            ("chat_fallback", CHAT_FALLBACK_FILE, None, None),
            ("qwen_shared", TEACHER_FALLBACK_FILE, None, None),
        ]

    def _should_use_local_cpu(self) -> bool:
        from backend.app.core.settings import AI_RUNTIME_MODE

        provider = os.getenv("CHAT_PROVIDER", "").strip().lower()
        if provider in ("hf_space", "gemini"):
            return False
        if provider == "local_cpu":
            return True
        return os.getenv("AI_RUNTIME_MODE", AI_RUNTIME_MODE).strip().lower() in ("local_cpu", "hybrid")

    def _try_local_cpu(self, message: str, history: List[Dict[str, str]], max_tokens: int, temperature: float) -> str:
        from backend.app.services.agents.base import Agent

        try:
            agent = Agent()
            reply = agent.generate_local_chat(
                self._local_cpu_messages(message, history),
                model_candidates=self._local_cpu_candidates(),
                max_tokens=max_tokens,
                temperature=temperature,
            )
            return truncate_repetition_loop(reply).strip()
        except Exception as error:
            logger.warning("Local CPU chat failed: %s", error)
            return ""

    def _try_hf_space(self, message, history, max_tokens, temperature) -> str:
        if os.getenv("CHAT_PROVIDER", "hf_space").strip().lower() == "gemini":
            return ""
        try:
            return truncate_repetition_loop(
                self._call_hf_space(message, history, max_tokens, temperature)
            ).strip()
        except Exception as error:
            logger.warning("Hugging Face Space %s failed; using Gemini: %s", self.space_id, error)
            return ""

    @spaces.GPU
    def generate_response(
        self,
        messages: List[Dict[str, str]],
        max_tokens: int = DEFAULT_MAX_TOKENS,
        temperature: float = 0.7,
    ) -> str:
        from backend.app.core.settings import AI_RUNTIME_MODE

        message, history = split_user_history(messages)
        if not message:
            return EMPTY_REPLY
        faq = get_faq_response(message, history)
        if faq:
            return faq
        pronunciation = lookup_pronunciation_reply(message, history)
        if pronunciation:
            return pronunciation

        if self._should_use_local_cpu():
            reply = self._try_local_cpu(message, history, max_tokens, temperature)
            if reply:
                return reply
            if os.getenv("AI_RUNTIME_MODE", AI_RUNTIME_MODE).strip().lower() == "local_cpu":
                return UNAVAILABLE_REPLY

        reply = self._try_hf_space(message, history, max_tokens, temperature)
        if reply:
            return reply
        try:
            agent, contents, config = self._gemini_request(message, history, max_tokens, temperature)
            response = agent.native_client.models.generate_content(
                model=agent.model_name, contents=contents, config=config
            )
            return truncate_repetition_loop(response.text or "").strip() or UNAVAILABLE_REPLY
        except Exception as error:
            logger.warning("Gemini chat failed: %s", error)
            return UNAVAILABLE_REPLY

    def stream_response(
        self,
        messages: List[Dict[str, str]],
        max_new_tokens: int = DEFAULT_MAX_TOKENS,
        temperature: float = 0.7,
        on_provider: Callable[[str, str | None], None] | None = None,
    ) -> Generator[str, None, None]:
        from backend.app.core.settings import AI_RUNTIME_MODE

        def report(provider: str, model: str | None = None) -> None:
            if on_provider:
                on_provider(provider, model)

        message, history = split_user_history(messages)
        if not message:
            report("faq")
            yield EMPTY_REPLY
            return
        faq = get_faq_response(message, history)
        if faq:
            report("faq")
            yield faq
            return
        pronunciation = lookup_pronunciation_reply(message, history)
        if pronunciation:
            report("dictionary", "CMUdict")
            yield pronunciation
            return

        if self._should_use_local_cpu():
            try:
                from backend.app.services.agents.base import Agent

                agent = Agent()
                started = False
                for model_key, chunk in agent.stream_local_chat(
                    self._local_cpu_messages(message, history),
                    model_candidates=self._local_cpu_candidates(),
                    max_tokens=max_new_tokens,
                    temperature=temperature,
                ):
                    if not started:
                        report("local_cpu", model_key)
                        started = True
                    yield chunk
                if started:
                    return
            except Exception as error:
                logger.warning("Local CPU chat stream failed: %s", error)
                if os.getenv("AI_RUNTIME_MODE", AI_RUNTIME_MODE).strip().lower() == "local_cpu":
                    report("unavailable")
                    yield UNAVAILABLE_REPLY
                    return

        reply = self._try_hf_space(message, history, max_new_tokens, temperature)
        if reply:
            report("hf_space", self.space_id)
            yield reply
            return
        try:
            agent, contents, config = self._gemini_request(message, history, max_new_tokens, temperature)
            started = False
            for chunk in agent.stream_response(contents, config=config):
                if not started:
                    report("gemini", agent.model_name)
                    started = True
                yield chunk
            if started:
                return
        except Exception as error:
            logger.warning("Gemini chat stream failed: %s", error)
        report("unavailable")
        yield UNAVAILABLE_REPLY


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    agent = ChatAgent(space_id="DeeplearningVN/chatbot-english")
    test_msg = [{"role": "user", "content": "Làm thế nào để phát âm âm /θ/?"}]
    print("\n[AI Tutor Response]:")
    print(agent.generate_response(test_msg))

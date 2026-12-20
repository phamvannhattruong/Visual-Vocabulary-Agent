"""Audio-Visual Fusion for isolated IPA practice assessments."""

from __future__ import annotations

import logging
from typing import Any, Dict, Optional

from backend.app.services.agents.voice import VoiceAgent
from backend.app.services.phoneme_recognition import PronunciationModelUnavailable
from backend.app.utils.audio import extract_audio_from_video

logger = logging.getLogger("backend.app.services.mouth_assessment.audio_fusion")

DEFAULT_EXAMPLE_WORDS: Dict[str, str] = {
    "iː": "see", "ɪ": "ship", "e": "bed", "æ": "cat", "ʌ": "cup", "ɑː": "car",
    "ɒ": "hot", "ɔː": "door", "ʊ": "book", "uː": "food", "ɜː": "bird", "ə": "about",
    "eɪ": "face", "aɪ": "my", "ɔɪ": "boy", "aʊ": "now", "əʊ": "go", "ɪə": "near",
    "eə": "hair", "ʊə": "tour",
    "p": "pen", "b": "bed", "t": "ten", "d": "dog", "k": "cat", "g": "go",
    "f": "fish", "v": "van", "θ": "think", "ð": "this", "s": "see", "z": "zoo",
    "ʃ": "she", "ʒ": "vision", "tʃ": "chair", "dʒ": "jump", "m": "man", "n": "name",
    "ŋ": "sing", "h": "hat", "l": "leg", "r": "red", "j": "yes", "w": "we",
}

_voice_agent: Optional[VoiceAgent] = None


def _get_voice_agent() -> VoiceAgent:
    global _voice_agent
    if _voice_agent is None:
        _voice_agent = VoiceAgent()
    return _voice_agent


def run_audio_check(
    video_bytes: bytes,
    target_ipa: str,
    voice_agent: Optional[VoiceAgent] = None,
    example_word: Optional[str] = None,
) -> Dict[str, Any]:
    """Extract WAV audio from video bytes and run isolated IPA / example-word recognition."""
    wav_bytes = extract_audio_from_video(video_bytes)
    if wav_bytes is None:
        return {
            "status": "no_audio",
            "heard_phones": [],
            "target_heard": False,
            "confused_with": None,
            "fusion_code": "no_audio",
            "fusion_message": "Không phát hiện âm thanh trong bản ghi. Hãy bật micro để được đánh giá cả âm thanh.",
        }

    resolved_word = (example_word or "").strip() or DEFAULT_EXAMPLE_WORDS.get(target_ipa)
    agent = voice_agent or _get_voice_agent()
    try:
        audio_eval = agent.check_isolated_phoneme(target_ipa, wav_bytes, example_word=resolved_word)
    except PronunciationModelUnavailable:
        return {
            "status": "unavailable",
            "heard_phones": [],
            "target_heard": False,
            "confused_with": None,
            "fusion_code": "unavailable",
            "fusion_message": "Chưa sẵn sàng mô hình đánh giá âm thanh trên máy chủ.",
        }
    except Exception as exc:
        logger.warning("Audio fusion failed (%s)", type(exc).__name__)
        return {
            "status": "unavailable",
            "heard_phones": [],
            "target_heard": False,
            "confused_with": None,
            "fusion_code": "unavailable",
            "fusion_message": "Không thể phân tích âm thanh lúc này.",
        }

    if audio_eval["status"] == "unclear":
        return {
            **audio_eval,
            "fusion_code": "unclear",
            "fusion_message": "Âm thanh quá nhỏ hoặc chưa rõ. Hãy nói to và rõ hơn gần micro.",
        }
    return audio_eval


def fuse_audio_and_mouth(
    audio_eval: Dict[str, Any],
    target_ipa: str,
    mouth_result: Dict[str, Any],
) -> Dict[str, Any]:
    """Combine precomputed audio phoneme evaluation with visual mouth comparison."""
    if audio_eval.get("status") != "evaluated":
        return audio_eval

    confused_with = audio_eval.get("confused_with")
    target_heard = bool(audio_eval.get("target_heard"))
    matched_mode = audio_eval.get("matched_mode", "isolated")
    word = audio_eval.get("example_word")
    word_score = audio_eval.get("word_score")
    feedback_code = (mouth_result.get("assessment") or {}).get("feedback_code")
    visual_ok = mouth_result.get("status") == "compared" and feedback_code in ("released", "closed", "review")

    if confused_with == "b" and target_ipa == "p":
        fusion_code = "voicing_mismatch"
        fusion_message = (
            "Khẩu hình phù hợp với âm môi, nhưng âm thanh nghe giống /b/ (có rung dây thanh). "
            "Hãy bật hơi mạnh hơn và không rung cổ họng để ra âm /p/."
        )
    elif confused_with == "p" and target_ipa == "b":
        fusion_code = "voicing_mismatch"
        fusion_message = (
            "Khẩu hình phù hợp với âm môi, nhưng âm thanh nghe giống /p/ (vô thanh). "
            "Hãy rung nhẹ dây thanh khi bật môi để ra âm /b/."
        )
    elif target_heard and target_ipa == "m":
        fusion_code = "nasal_confirmed"
        if matched_mode == "example_word" and word and word_score is not None:
            fusion_message = f"Đã xác nhận âm mũi /m/ qua khẩu hình và từ ví dụ '{word}' ({word_score}%)."
        else:
            fusion_message = "Đã xác nhận âm mũi /m/ qua cả khẩu hình khép môi và âm thanh ngân."
    elif target_heard and visual_ok:
        fusion_code = "matched"
        if matched_mode == "example_word" and word and word_score is not None:
            fusion_message = f"Tuyệt vời! Bạn đã đọc tốt từ ví dụ '{word}' ({word_score}%) với khẩu hình chuẩn xác."
        else:
            fusion_message = "Tuyệt vời! Cả khẩu hình và âm thanh đều khớp với âm mục tiêu."
    elif target_heard:
        fusion_code = "audio_ok_adjust_mouth"
        if matched_mode == "example_word" and word and word_score is not None:
            fusion_message = f"Bạn đã đọc tốt từ ví dụ '{word}' ({word_score}%); hãy điều chỉnh thêm khẩu hình theo gợi ý."
        else:
            fusion_message = "Đã nghe ra âm mục tiêu trong bản ghi; bạn hãy điều chỉnh thêm khẩu hình theo gợi ý."
    else:
        fusion_code = "sound_not_heard"
        fusion_message = "Chưa nghe rõ âm mục tiêu trong bản ghi. Hãy phát âm dứt khoát và rõ ràng hơn."

    return {
        **audio_eval,
        "fusion_code": fusion_code,
        "fusion_message": fusion_message,
    }


def assess_audio_for_mouth(
    video_bytes: bytes,
    target_ipa: str,
    mouth_result: Dict[str, Any],
    voice_agent: Optional[VoiceAgent] = None,
    example_word: Optional[str] = None,
) -> Dict[str, Any]:
    """Extract audio from a practice video and fuse phoneme recognition with mouth comparison."""
    audio_eval = run_audio_check(video_bytes, target_ipa, voice_agent=voice_agent, example_word=example_word)
    return fuse_audio_and_mouth(audio_eval, target_ipa, mouth_result)


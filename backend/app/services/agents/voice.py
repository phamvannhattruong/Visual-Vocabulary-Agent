"""VoiceAgent for offline-capable CPU pronunciation evaluation and speech synthesis."""

import io
import logging
import re
from threading import Lock
import wave

from gtts import gTTS
import numpy as np

from backend.app.core.settings import (
    PIPER_VOICE_MODEL,
    PRONUNCIATION_CPU_THREADS,
    VOICE_ASR_FALLBACK,
    VOICE_TTS_PRIMARY,
    VOICE_WHISPER_MODEL,
)
from backend.app.schemas.pronunciation import PronunciationEvaluation
from backend.app.services.model_manager import ModelUnavailableError, get_model_manager
from backend.app.services.phoneme_recognition import (
    PhonemeRecognizer,
    PronunciationModelUnavailable,
)
from backend.app.utils.audio import InvalidRecording
from backend.app.utils.pronunciation import (
    arpabet_to_ipa,
    grade_pronunciation,
    reference_pronunciations,
    word_pronunciation_variants,
)

logger = logging.getLogger("backend.app.services.agents.voice")


class VoiceAgent:
    """Speech evaluation (OpenPronounce ONNX + faster-whisper CPU fallback) and TTS (Piper + gTTS fallback)."""

    def __init__(self, default_language: str = "en"):
        self.default_language = default_language
        self._recognizer: PhonemeRecognizer | None = None
        self._load_lock = Lock()

    def _synthesize_with_piper(self, text: str) -> bytes | None:
        """Synthesize English speech offline on CPU using Piper TTS."""
        voice = get_model_manager().get_piper_voice("piper_en", PIPER_VOICE_MODEL)
        audio_stream = io.BytesIO()
        with wave.open(audio_stream, "wb") as wav_file:
            voice.synthesize_wav(text, wav_file)
        return audio_stream.getvalue()

    def convert_text_to_speech(self, text: str, language: str = "en"):
        """Generate speech audio using Piper CPU TTS first, falling back to gTTS."""
        if not text:
            return None

        if VOICE_TTS_PRIMARY == "piper" and language.lower().startswith("en"):
            try:
                return self._synthesize_with_piper(text)
            except ModelUnavailableError:
                pass
            except Exception as exc:
                logger.warning("Piper TTS failed (%s); falling back to gTTS.", type(exc).__name__)

        try:
            tts = gTTS(text=text, lang=language, slow=True)
            audio_stream = io.BytesIO()
            tts.write_to_fp(audio_stream)
            return audio_stream.getvalue()
        except Exception as exc:
            logger.warning("Error in Voice Agent gTTS fallback: %s", exc)
            return None

    def create_vocabulary_audio(self, vocab_list: list):
        combined_text = ", ".join(vocab_list)
        return self.convert_text_to_speech(combined_text, language=self.default_language)

    def create_lesson_audio(self, lesson_md: str):
        clean_text = lesson_md.replace("#", "").replace("*", "").replace("_", "").strip()
        return self.convert_text_to_speech(clean_text, language=self.default_language)

    def _recognize_with_whisper_fallback(self, audio_bytes: bytes) -> list[str]:
        """Fallback CPU ASR using faster-whisper, mapped to IPA phones via CMUdict."""
        if VOICE_ASR_FALLBACK != "faster-whisper":
            raise PronunciationModelUnavailable

        try:
            model = get_model_manager().get_whisper_model(
                "whisper_fallback",
                model_size=VOICE_WHISPER_MODEL,
                cpu_threads=PRONUNCIATION_CPU_THREADS,
            )
        except ModelUnavailableError as exc:
            raise PronunciationModelUnavailable from exc

        with wave.open(io.BytesIO(audio_bytes), "rb") as wav:
            pcm = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2")
        if pcm.size < 400:
            raise InvalidRecording("Bản ghi quá ngắn. Hãy thu âm lại.")
        samples = pcm.astype(np.float32) / 32768.0
        if samples.min() == samples.max():
            raise InvalidRecording("Không nghe rõ giọng nói. Hãy thu âm lại.")

        segments, _ = model.transcribe(samples, language="en", beam_size=1)
        transcript = " ".join(segment.text for segment in segments).strip().lower()
        words = re.findall(r"[a-z]+(?:'[a-z]+)?", transcript)
        if not words:
            raise InvalidRecording("Không nghe rõ các âm trong bản ghi. Hãy thu âm lại.")

        phones: list[str] = []
        for word in words:
            variants = word_pronunciation_variants(word)
            if variants:
                phones.extend(arpabet_to_ipa(phone) for phone in variants[0])
        if not phones:
            raise InvalidRecording("Không nghe rõ các âm trong bản ghi. Hãy thu âm lại.")
        return phones

    def check_speech(self, target_word: str, audio_bytes: bytes) -> PronunciationEvaluation:
        """Evaluate a decoded WAV recording against the target word using CPU models."""
        references = reference_pronunciations(target_word)
        try:
            with self._load_lock:
                if self._recognizer is None:
                    self._recognizer = PhonemeRecognizer()
            observed_phones = self._recognizer.recognize(audio_bytes)
        except PronunciationModelUnavailable:
            logger.info("OpenPronounce unavailable; attempting faster-whisper CPU fallback.")
            observed_phones = self._recognize_with_whisper_fallback(audio_bytes)
        return grade_pronunciation(references, observed_phones)

    def check_isolated_phoneme(
        self,
        target_ipa: str,
        wav_bytes: bytes,
        example_word: str | None = None,
    ) -> dict:
        """Evaluate an isolated IPA sound or its example word from a WAV clip on CPU."""
        normalize_ipa = lambda sym: sym.strip().strip("/").replace("ː", "").replace("g", "ɡ")
        target_base = normalize_ipa(target_ipa)
        try:
            with self._load_lock:
                if self._recognizer is None:
                    self._recognizer = PhonemeRecognizer()
            heard_phones = self._recognizer.recognize(wav_bytes)
        except InvalidRecording:
            return {
                "status": "unclear",
                "target_ipa": target_ipa,
                "heard_phones": [],
                "target_heard": False,
                "confused_with": None,
                "example_word": example_word,
                "word_score": None,
                "matched_mode": "isolated",
            }

        heard_bases = [normalize_ipa(p) for p in heard_phones]
        target_heard = target_base in heard_bases
        confused_with = None
        if not target_heard:
            if target_base == "p" and "b" in heard_bases:
                confused_with = "b"
            elif target_base == "b" and "p" in heard_bases:
                confused_with = "p"

        word_score = None
        word_feedback = None
        matched_mode = "isolated"
        clean_word = (example_word or "").strip()
        if clean_word and len(heard_phones) >= 2:
            try:
                refs = reference_pronunciations(clean_word)
                word_eval = grade_pronunciation(refs, heard_phones)
                word_score = word_eval.score
                word_feedback = word_eval.feedback
                if target_heard and word_score >= 75:
                    matched_mode = "example_word"
            except InvalidRecording:
                pass

        return {
            "status": "evaluated",
            "target_ipa": target_ipa,
            "heard_phones": heard_phones,
            "target_heard": target_heard,
            "confused_with": confused_with,
            "example_word": clean_word or None,
            "word_score": word_score,
            "word_feedback": word_feedback,
            "matched_mode": matched_mode,
        }

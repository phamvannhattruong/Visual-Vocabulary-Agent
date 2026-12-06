import io
from threading import Lock

from gtts import gTTS

from backend.app.schemas.pronunciation import PronunciationEvaluation
from backend.app.services.phoneme_recognition import PhonemeRecognizer
from backend.app.utils.pronunciation import grade_pronunciation, reference_pronunciations


class VoiceAgent:
    def __init__(self, default_language: str = 'en'):
        self.default_language = default_language
        self._recognizer: PhonemeRecognizer | None = None
        self._load_lock = Lock()

    def convert_text_to_speech(self, text: str, language: str = 'en'):
        if not text:
            return None
        try:
            tts = gTTS(text=text, lang=language, slow=True)
            audio_stream = io.BytesIO()
            tts.write_to_fp(audio_stream)
            return audio_stream.getvalue()
        except Exception as e:
            print(f"Error in Voice Agent TTS: {e}")
            return None

    def create_vocabulary_audio(self, vocab_list: list):
        combined_text = ", ".join(vocab_list)
        return self.convert_text_to_speech(combined_text, language=self.default_language)

    def create_lesson_audio(self, lesson_md: str):
        clean_text = lesson_md.replace("#", "").replace("*", "").replace("_", "").strip()
        return self.convert_text_to_speech(clean_text, language=self.default_language)

    def check_speech(self, target_word: str, audio_bytes: bytes) -> PronunciationEvaluation:
        """Evaluate a decoded WAV recording against the target word."""
        references = reference_pronunciations(target_word)
        with self._load_lock:
            if self._recognizer is None:
                self._recognizer = PhonemeRecognizer()
        return grade_pronunciation(references, self._recognizer.recognize(audio_bytes))

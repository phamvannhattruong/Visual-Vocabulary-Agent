import io
import struct
import unittest
import wave
from unittest.mock import Mock, patch

import av
import numpy as np
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx import ReadTimeout
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.api.routes import learning
from backend.app.db import crud
from backend.app.db.base import Base
from backend.app.db.models import PronunciationLog
from backend.app.services.agents.voice import VoiceAgent
from backend.app.services.phoneme_recognition import PhonemeRecognizer, PronunciationModelUnavailable
from backend.app.utils.audio import InvalidRecording


class TestPronunciation(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(learning.router, prefix="/api/v1")
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.voice_agent = VoiceAgent()
        self.recognizer = Mock(spec=PhonemeRecognizer)
        self.voice_agent._recognizer = self.recognizer

    @staticmethod
    def wav_recording(sample=500):
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as wav:
            wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            wav.writeframes(struct.pack("<hh", sample, -sample) * 800)
        return buffer.getvalue()

    def evaluate(self, audio, media_type="audio/wav", target_word=" bottle "):
        return self.client.post(
            "/api/v1/evaluate-pronunciation",
            data={"target_word": target_word, "user_id": "7"},
            files={"audio_file": ("recording", audio, media_type)},
        )

    def test_valid_zero_is_returned_and_saved(self):
        engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        sessions = sessionmaker(bind=engine)
        self.recognizer.recognize.return_value = ["k", "uː", "p"]
        with (
            patch.object(learning, "get_voice_agent", return_value=self.voice_agent),
            patch.object(crud, "SessionLocal", sessions),
        ):
            response = self.evaluate(self.wav_recording())

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["score"], 0)
        with sessions() as db:
            saved = db.query(PronunciationLog).one()
            self.assertEqual((saved.target_word, saved.score, saved.user_id), ("bottle", 0, 7))

    def test_browser_formats_are_decoded_and_resent_as_wav(self):
        for media_type, container_format, codec in (
            ("audio/webm;codecs=opus", "webm", "libopus"),
            ("audio/mp4", "mp4", "aac"),
        ):
            with self.subTest(media_type=media_type):
                data = io.BytesIO()
                with av.open(data, mode="w", format=container_format) as recording:
                    stream = recording.add_stream(codec, rate=48000)
                    stream.layout = "mono"
                    time = np.arange(4800) / 48000
                    samples = (4000 * np.sin(2 * np.pi * 440 * time)).astype(np.int16)[None, :]
                    frame = av.AudioFrame.from_ndarray(samples, format="s16", layout="mono")
                    frame.sample_rate = 48000
                    for packet in stream.encode(frame) + stream.encode(None):
                        recording.mux(packet)

                with (
                    patch.object(learning, "get_voice_agent", return_value=self.voice_agent),
                    patch.object(self.recognizer, "recognize", return_value=["b", "ɑː", "ɾ", "əl"]) as recognize,
                    patch.object(learning, "background_save_pronunciation_log"),
                ):
                    response = self.evaluate(data.getvalue(), media_type)

                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["score"], 100)
                with wave.open(io.BytesIO(recognize.call_args.args[0]), "rb") as decoded:
                    self.assertEqual((decoded.getnchannels(), decoded.getframerate()), (1, 16000))
                    self.assertGreater(decoded.getnframes(), 0)

    def test_invalid_or_silent_audio_is_rejected_before_model_call(self):
        for audio, media_type in (
            (b"", "audio/wav"),
            (b"invalid recording", "audio/wav"),
            (self.wav_recording(0), "audio/wav"),
            (self.wav_recording(), "application/json"),
        ):
            with (
                self.subTest(media_type=media_type),
                patch.object(learning, "get_voice_agent") as get_agent,
                patch.object(learning, "background_save_pronunciation_log") as save,
            ):
                response = self.evaluate(audio, media_type)
                self.assertEqual(response.status_code, 422, response.text)
                get_agent.assert_not_called()
                save.assert_not_called()

    def test_model_errors_never_save_a_pronunciation_score(self):
        for error, status in (
            (ValueError("invalid logits"), 502),
            (InvalidRecording("Không nghe rõ các âm."), 422),
            (PronunciationModelUnavailable(), 503),
            (ReadTimeout("provider timed out"), 504),
            (RuntimeError("provider unavailable"), 502),
        ):
            with (
                self.subTest(error=error),
                patch.object(learning, "get_voice_agent", return_value=self.voice_agent),
                patch.object(self.recognizer, "recognize", side_effect=error),
                patch.object(learning, "background_save_pronunciation_log") as save,
            ):
                response = self.evaluate(self.wav_recording())
                self.assertEqual(response.status_code, status, response.text)
                self.assertNotIn("score", response.json())
                save.assert_not_called()

    def test_general_pronunciation_compares_phones_before_saving_the_score(self):
        for target, heard, score, feedback in (
            ("cup", ["k", "ʌ", "p"], 100, "khớp"),
            ("cup", ["k", "uː", "p"], 67, "/u/ ở chỗ cần âm /ʌ/"),
            ("ship", ["ʃ", "iː", "p"], 67, "/i/ ở chỗ cần âm /ɪ/"),
            ("pen", ["p", "ɛ"], 67, "Chưa nghe thấy âm /n/"),
            ("cat", ["k", "æ", "t", "ə"], 74, "âm thừa /ə/"),
            ("read", ["ɹ", "ɛ", "d"], 100, "khớp"),
            ("read", ["ɹ", "iː", "d"], 100, "khớp"),
            ("cell phone", ["s", "ɛ", "ɫ", "f", "oʊ", "n"], 100, "khớp"),
        ):
            with (
                self.subTest(target=target, heard=heard),
                patch.object(learning, "get_voice_agent", return_value=self.voice_agent),
                patch.object(self.recognizer, "recognize", return_value=heard),
                patch.object(learning, "background_save_pronunciation_log") as save,
            ):
                response = self.evaluate(self.wav_recording(), target_word=target)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["score"], score)
                self.assertIn(feedback, response.json()["feedback"])
                self.assertEqual(save.call_args.kwargs["score"], score)

    def test_word_without_a_reference_does_not_create_a_score(self):
        with (
            patch.object(learning, "get_voice_agent", return_value=self.voice_agent),
            patch.object(learning, "background_save_pronunciation_log") as save,
        ):
            response = self.evaluate(self.wav_recording(), target_word="zzvqz")

        self.assertEqual(response.status_code, 422)
        self.assertIn("phiên âm tham chiếu", response.json()["detail"])
        self.recognizer.recognize.assert_not_called()
        save.assert_not_called()

    def test_onnx_decoder_keeps_repeated_phones_separated_by_ctc_blank(self):
        recognizer = object.__new__(PhonemeRecognizer)
        recognizer.tokens = {0: "<pad>", 1: "t", 2: "æ", 3: "<unk>"}
        recognizer.session = Mock()
        ids = [0, 1, 1, 0, 1, 2, 2, 0]
        recognizer.session.run.return_value = [np.eye(4, dtype=np.float32)[ids][None, :]]

        self.assertEqual(recognizer.recognize(self.wav_recording()), ["t", "t", "æ"])
        outputs, inputs = recognizer.session.run.call_args.args
        self.assertEqual(outputs, ["logits"])
        waveform = inputs["input_values"]
        self.assertEqual(waveform.dtype, np.float32)
        self.assertEqual(waveform.shape, (1, 4800))
        self.assertAlmostEqual(float(waveform.mean()), 0)
        self.assertAlmostEqual(float(waveform.std()), 1)

        for token_id in (0, 3):
            recognizer.session.run.return_value = [np.eye(4, dtype=np.float32)[[token_id]][None, :]]
            with self.subTest(token_id=token_id), self.assertRaises(InvalidRecording):
                recognizer.recognize(self.wav_recording())

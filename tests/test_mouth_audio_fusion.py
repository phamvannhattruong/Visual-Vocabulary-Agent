"""Unit tests for Audio-Visual Fusion in mouth assessment."""

import io
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock
import wave

import av
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.services.agents.voice import VoiceAgent
from backend.app.services.mouth_assessment.audio_fusion import assess_audio_for_mouth
from backend.app.services.phoneme_recognition import PronunciationModelUnavailable
from backend.app.utils.audio import InvalidRecording, extract_audio_from_video


def _make_webm_clip(*, with_audio: bool) -> bytes:
    buf = io.BytesIO()
    with av.open(buf, mode="w", format="webm") as container:
        vstream = container.add_stream("libvpx", rate=10)
        vstream.width = 64
        vstream.height = 64
        vstream.pix_fmt = "yuv420p"
        astream = None
        if with_audio:
            astream = container.add_stream("libopus", rate=48000)
            astream.layout = "mono"

        vframe = av.VideoFrame.from_ndarray(np.zeros((64, 64, 3), dtype=np.uint8), format="rgb24")
        for pkt in vstream.encode(vframe) + vstream.encode(None):
            container.mux(pkt)

        if astream is not None:
            t = np.arange(4800) / 48000
            pcm = (4000 * np.sin(2 * np.pi * 440 * t)).astype(np.int16)[None, :]
            aframe = av.AudioFrame.from_ndarray(pcm, format="s16", layout="mono")
            aframe.sample_rate = 48000
            for pkt in astream.encode(aframe) + astream.encode(None):
                container.mux(pkt)
    return buf.getvalue()


class TestMouthAudioFusion(unittest.TestCase):
    def test_extract_audio_from_video_handles_audio_and_video_only(self):
        wav_bytes = extract_audio_from_video(_make_webm_clip(with_audio=True))
        self.assertIsNotNone(wav_bytes)
        with wave.open(io.BytesIO(wav_bytes), "rb") as wav:
            self.assertEqual((wav.getnchannels(), wav.getframerate()), (1, 16000))
            self.assertGreater(wav.getnframes(), 0)

        self.assertIsNone(extract_audio_from_video(_make_webm_clip(with_audio=False)))

    def test_isolated_phoneme_voicing_and_fusion_messages(self):
        agent = VoiceAgent()
        recognizer = Mock()
        agent._recognizer = recognizer

        # /p/ vs /b/ confusion
        recognizer.recognize.return_value = ["b"]
        mouth_ok = {"status": "compared", "assessment": {"feedback_code": "released"}}
        res_p = assess_audio_for_mouth(_make_webm_clip(with_audio=True), "p", mouth_ok, voice_agent=agent)
        self.assertEqual(res_p["status"], "evaluated")
        self.assertEqual(res_p["fusion_code"], "voicing_mismatch")
        self.assertIn("/b/", res_p["fusion_message"])

        # /m/ nasal confirmed
        recognizer.recognize.return_value = ["m"]
        mouth_m = {"status": "compared", "assessment": {"feedback_code": "closed"}}
        res_m = assess_audio_for_mouth(_make_webm_clip(with_audio=True), "m", mouth_m, voice_agent=agent)
        self.assertEqual(res_m["fusion_code"], "nasal_confirmed")

        # /iː/ matched
        recognizer.recognize.return_value = ["i"]
        mouth_i = {"status": "compared", "assessment": {"feedback_code": "review"}}
        res_i = assess_audio_for_mouth(_make_webm_clip(with_audio=True), "iː", mouth_i, voice_agent=agent)
        self.assertEqual(res_i["fusion_code"], "matched")

    def test_audio_fusion_graceful_when_no_audio_or_model_unavailable(self):
        mouth_ok = {"status": "compared", "assessment": {"feedback_code": "review"}}
        res_no_audio = assess_audio_for_mouth(_make_webm_clip(with_audio=False), "iː", mouth_ok)
        self.assertEqual(res_no_audio["status"], "no_audio")

        agent = VoiceAgent()
        recognizer = Mock()
        recognizer.recognize.side_effect = PronunciationModelUnavailable()
        agent._recognizer = recognizer
        res_unavail = assess_audio_for_mouth(_make_webm_clip(with_audio=True), "iː", mouth_ok, voice_agent=agent)
        self.assertEqual(res_unavail["status"], "unavailable")

        recognizer.recognize.side_effect = InvalidRecording("too quiet")
        res_unclear = assess_audio_for_mouth(_make_webm_clip(with_audio=True), "iː", mouth_ok, voice_agent=agent)
        self.assertEqual(res_unclear["status"], "unclear")

    def test_example_word_scoring_and_voicing_confusion(self):
        agent = VoiceAgent()
        recognizer = Mock()
        agent._recognizer = recognizer

        # Reading full example word "pen" for target /p/ (default example word fallback)
        recognizer.recognize.return_value = ["p", "ɛ", "n"]
        mouth_ok = {"status": "compared", "assessment": {"feedback_code": "released"}}
        res_pen = assess_audio_for_mouth(_make_webm_clip(with_audio=True), "p", mouth_ok, voice_agent=agent)
        self.assertEqual(res_pen["matched_mode"], "example_word")
        self.assertEqual(res_pen["example_word"], "pen")
        self.assertEqual(res_pen["word_score"], 100)
        self.assertEqual(res_pen["fusion_code"], "matched")
        self.assertIn("pen", res_pen["fusion_message"])

        # Reading "ben" instead of "pen" for target /p/ -> still catches voicing_mismatch
        recognizer.recognize.return_value = ["b", "ɛ", "n"]
        res_ben = assess_audio_for_mouth(_make_webm_clip(with_audio=True), "p", mouth_ok, voice_agent=agent, example_word="pen")
        self.assertEqual(res_ben["fusion_code"], "voicing_mismatch")
        self.assertEqual(res_ben["confused_with"], "b")


if __name__ == "__main__":
    unittest.main()


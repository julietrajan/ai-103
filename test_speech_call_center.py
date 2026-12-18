"""Offline tests: python -m unittest test_speech_call_center"""

from io import BytesIO
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch
import wave

import azure.cognitiveservices.speech as speechsdk
from streamlit.testing.v1 import AppTest

from speech_call_center import (
    MAX_AUDIO_SECONDS,
    SpeechDemoError,
    TranslatedSpeech,
    pcm_frames,
    speech_endpoint,
    synthesize,
    translate_audio,
)


def wav_bytes(seconds: int = 1, rate: int = 16000) -> bytes:
    output = BytesIO()
    with wave.open(output, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(rate)
        audio.writeframes(b"\0\0" * rate * seconds)
    return output.getvalue()


class SpeechCallCenterTests(unittest.TestCase):
    def test_foundry_project_resolves_to_same_resource_speech_endpoint(self):
        for configured in (
            "https://demo.services.ai.azure.com/api/projects/support",
            "https://demo.cognitiveservices.azure.com",
        ):
            with self.subTest(endpoint=configured), patch.dict(
                "os.environ", {"FOUNDRY_PROJECT_ENDPOINT": configured}
            ):
                self.assertEqual(
                    speech_endpoint(), "https://demo.cognitiveservices.azure.com"
                )
        with patch.dict("os.environ", {"FOUNDRY_PROJECT_ENDPOINT": "http://example.com"}):
            with self.assertRaises(ValueError):
                speech_endpoint()

    def test_recorder_pcm_is_extracted_and_invalid_audio_is_rejected(self):
        self.assertEqual(pcm_frames(wav_bytes()), b"\0\0" * 16000)
        for invalid in (
            b"not a wav",
            wav_bytes(rate=8000),
            wav_bytes(seconds=0),
            wav_bytes(seconds=MAX_AUDIO_SECONDS + 1),
            wav_bytes()[:-2],
        ):
            with self.subTest(size=len(invalid)), self.assertRaises(ValueError):
                pcm_frames(invalid)

    def translate(self, reason, translations=None, source="English", target="Hindi"):
        result = SimpleNamespace(
            reason=reason, text="Recognized speech", translations=translations or {}
        )
        recognizer = MagicMock()
        recognizer.recognize_once_async.return_value.get.return_value = result
        with (
            patch("speech_call_center.AzureCliCredential"),
            patch("speech_call_center.speech_endpoint", return_value="https://demo.cognitiveservices.azure.com"),
            patch("speech_call_center.speechsdk.translation.SpeechTranslationConfig") as config,
            patch("speech_call_center.speechsdk.translation.TranslationRecognizer", return_value=recognizer),
            patch("speech_call_center.synthesize", return_value=b"translated audio") as speak,
        ):
            output = translate_audio(wav_bytes(), source, target)
        return output, config, speak

    def test_both_directions_synthesize_the_actual_translation(self):
        for source, target, code, locale in (
            ("English", "Hindi", "hi", "en-US"),
            ("Hindi", "English", "en", "hi-IN"),
        ):
            with self.subTest(source=source):
                result, config, speak = self.translate(
                    speechsdk.ResultReason.TranslatedSpeech,
                    {code: "Actual translation"},
                    source,
                    target,
                )
                self.assertEqual(result.translated_text, "Actual translation")
                self.assertEqual(result.audio, b"translated audio")
                self.assertEqual(config.call_args.kwargs["speech_recognition_language"], locale)
                self.assertEqual(config.call_args.kwargs["target_languages"], [code])
                self.assertIn("token_credential", config.call_args.kwargs)
                speak.assert_called_once_with("Actual translation", target)

    def test_no_match_cancellation_and_missing_translation_do_not_fake_success(self):
        for reason in (
            speechsdk.ResultReason.NoMatch,
            speechsdk.ResultReason.Canceled,
            speechsdk.ResultReason.TranslatedSpeech,
        ):
            with self.subTest(reason=reason), self.assertRaises(SpeechDemoError):
                self.translate(reason)

    def test_synthesis_failure_is_not_returned_as_playable_audio(self):
        result = SimpleNamespace(reason=speechsdk.ResultReason.Canceled, audio_data=b"")
        with (
            patch("speech_call_center.AzureCliCredential"),
            patch("speech_call_center.speech_endpoint", return_value="https://demo.cognitiveservices.azure.com"),
            patch("speech_call_center.speechsdk.SpeechConfig"),
            patch("speech_call_center.speechsdk.SpeechSynthesizer") as factory,
        ):
            factory.return_value.speak_text_async.return_value.get.return_value = result
            with self.assertRaises(SpeechDemoError):
                synthesize("A fictional reply", "English")


class SpeechCallCenterAppTests(unittest.TestCase):
    def test_sample_reply_uses_selected_language_and_switch_clears_audio(self):
        app = AppTest.from_file("app_speech_call_center.py").run()
        self.assertEqual(len(app.exception), 0)
        self.assertTrue(app.button[0].disabled)
        with (
            patch("speech_call_center.synthesize", return_value=b"native audio"),
            patch(
                "speech_call_center.translate_audio",
                return_value=TranslatedSpeech("Native reply", "English reply", wav_bytes()),
            ) as translate,
        ):
            app.button[1].click().run()
        self.assertEqual(len(app.exception), 0)
        translate.assert_called_once_with(b"native audio", "Hindi", "English")
        self.assertEqual(len(app.get("audio")), 2)
        app.selectbox[0].select("Spanish").run()
        self.assertEqual(len(app.get("audio")), 0)
        self.assertNotIn("speech_agent_turn", app.session_state)

    def test_sample_failure_shows_error_without_audio(self):
        app = AppTest.from_file("app_speech_call_center.py").run()
        with patch("speech_call_center.synthesize", side_effect=SpeechDemoError("Service failed")):
            app.button[1].click().run()
        self.assertEqual(len(app.exception), 0)
        self.assertEqual(len(app.get("audio")), 0)
        self.assertEqual(app.error[0].value, "Service failed")


if __name__ == "__main__":
    unittest.main()

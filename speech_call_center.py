"""Short-turn speech translation using the existing Foundry resource."""

from dataclasses import dataclass
from io import BytesIO
import os
from pathlib import Path
from urllib.parse import urlsplit
import wave

import azure.cognitiveservices.speech as speechsdk
from azure.identity import AzureCliCredential
from dotenv import load_dotenv


load_dotenv(Path(__file__).with_name(".env"))
MAX_AUDIO_SECONDS = 20
SAMPLE_CALLER = "I cannot sign in to my account, can you help me reset my password?"


@dataclass(frozen=True)
class Language:
    locale: str
    translation_code: str
    voice: str
    sample_reply: str


LANGUAGES = {
    "English": Language(
        "en-US", "en", "en-US-JennyNeural",
        "I can help you reset your password, please check your email for the reset link.",
    ),
    "Hindi": Language(
        "hi-IN", "hi", "hi-IN-SwaraNeural",
        "मैं आपका पासवर्ड रीसेट करने में मदद कर सकती हूँ, कृपया रीसेट लिंक के लिए अपना ईमेल देखें।",
    ),
    "Tamil": Language(
        "ta-IN", "ta", "ta-IN-PallaviNeural",
        "உங்கள் கடவுச்சொல்லை மீட்டமைக்க உதவுகிறேன், மீட்டமைப்பு இணைப்பிற்கு உங்கள் மின்னஞ்சலைப் பார்க்கவும்.",
    ),
    "Telugu": Language(
        "te-IN", "te", "te-IN-ShrutiNeural",
        "మీ పాస్‌వర్డ్‌ను రీసెట్ చేయడంలో సహాయం చేస్తాను, రీసెట్ లింక్ కోసం మీ ఇమెయిల్‌ను చూడండి.",
    ),
    "Spanish": Language(
        "es-ES", "es", "es-ES-ElviraNeural",
        "Puedo ayudarle a restablecer su contraseña, revise su correo electrónico para encontrar el enlace.",
    ),
    "French": Language(
        "fr-FR", "fr", "fr-FR-DeniseNeural",
        "Je peux vous aider à réinitialiser votre mot de passe, consultez votre e-mail pour le lien.",
    ),
    "German": Language(
        "de-DE", "de", "de-DE-KatjaNeural",
        "Ich helfe Ihnen, Ihr Passwort zurückzusetzen, bitte prüfen Sie Ihre E-Mail auf den Link.",
    ),
    "Japanese": Language(
        "ja-JP", "ja", "ja-JP-NanamiNeural",
        "パスワードのリセットをお手伝いしますので、リセット用のリンクが届いているかメールをご確認ください。",
    ),
}


@dataclass(frozen=True)
class TranslatedSpeech:
    original_text: str
    translated_text: str
    audio: bytes


class SpeechDemoError(RuntimeError):
    """A service failure that is safe to show without request contents."""


def speech_endpoint() -> str:
    parsed = urlsplit(os.environ.get("FOUNDRY_PROJECT_ENDPOINT", "").strip())
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or not parsed.hostname.endswith(
            (".services.ai.azure.com", ".cognitiveservices.azure.com")
        )
        or parsed.username
        or parsed.password
        or parsed.port
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Set FOUNDRY_PROJECT_ENDPOINT to your Foundry HTTPS project endpoint.")
    hostname = parsed.hostname
    if hostname.endswith(".services.ai.azure.com"):
        hostname = hostname.removesuffix(".services.ai.azure.com") + ".cognitiveservices.azure.com"
    return f"https://{hostname}"


def synthesize(text: str, language: str) -> bytes:
    if language not in LANGUAGES or not text.strip():
        raise ValueError("Select a supported language and provide nonempty text.")
    with AzureCliCredential(process_timeout=60) as credential:
        config = speechsdk.SpeechConfig(
            endpoint=speech_endpoint(), token_credential=credential
        )
        config.speech_synthesis_voice_name = LANGUAGES[language].voice
        config.set_speech_synthesis_output_format(
            speechsdk.SpeechSynthesisOutputFormat.Riff16Khz16BitMonoPcm
        )
        synthesizer = speechsdk.SpeechSynthesizer(speech_config=config, audio_config=None)
        result = synthesizer.speak_text_async(text).get()
    if result.reason != speechsdk.ResultReason.SynthesizingAudioCompleted or not result.audio_data:
        raise SpeechDemoError(
            "Speech synthesis failed. Check Speech access, voice availability, and network access."
        )
    return bytes(result.audio_data)


def pcm_frames(wav_audio: bytes) -> bytes:
    if len(wav_audio) > MAX_AUDIO_SECONDS * 16000 * 2 + 4096:
        raise ValueError(f"Record one short sentence, at most {MAX_AUDIO_SECONDS} seconds.")
    try:
        with wave.open(BytesIO(wav_audio), "rb") as audio:
            if (
                audio.getnchannels() != 1
                or audio.getsampwidth() != 2
                or audio.getframerate() != 16000
                or audio.getcomptype() != "NONE"
            ):
                raise ValueError("Use the browser recorder: mono, 16-bit, 16 kHz WAV is required.")
            count = audio.getnframes()
            if not 0 < count <= MAX_AUDIO_SECONDS * 16000:
                raise ValueError(f"Record between 0 and {MAX_AUDIO_SECONDS} seconds of speech.")
            frames = audio.readframes(count)
            if len(frames) != count * 2:
                raise ValueError("The recording is incomplete. Please record it again.")
            return frames
    except (wave.Error, EOFError) as error:
        raise ValueError("Invalid WAV recording. Please record it again.") from error


def translate_audio(wav_audio: bytes, source: str, target: str) -> TranslatedSpeech:
    if source not in LANGUAGES or target not in LANGUAGES or source == target:
        raise ValueError("Choose two different supported languages.")
    frames = pcm_frames(wav_audio)
    with AzureCliCredential(process_timeout=60) as credential:
        config = speechsdk.translation.SpeechTranslationConfig(
            endpoint=speech_endpoint(),
            token_credential=credential,
            speech_recognition_language=LANGUAGES[source].locale,
            target_languages=[LANGUAGES[target].translation_code],
        )
        config.set_property(
            speechsdk.PropertyId.SpeechServiceConnection_InitialSilenceTimeoutMs, "5000"
        )
        stream = speechsdk.audio.PushAudioInputStream(
            stream_format=speechsdk.audio.AudioStreamFormat(
                samples_per_second=16000, bits_per_sample=16, channels=1
            )
        )
        try:
            stream.write(frames)
            stream.close()
            recognizer = speechsdk.translation.TranslationRecognizer(
                translation_config=config,
                audio_config=speechsdk.audio.AudioConfig(stream=stream),
            )
            result = recognizer.recognize_once_async().get()
        finally:
            stream.close()
    if result.reason == speechsdk.ResultReason.NoMatch:
        raise SpeechDemoError("No speech was recognized. Record one clear sentence and try again.")
    if result.reason != speechsdk.ResultReason.TranslatedSpeech:
        raise SpeechDemoError(
            "Speech translation failed. Check az login, resource-level Speech permissions, "
            "language availability, and network access."
        )
    translation = result.translations.get(LANGUAGES[target].translation_code, "")
    if not result.text.strip() or not translation.strip():
        raise SpeechDemoError("Speech returned an incomplete translation. Please try again.")
    return TranslatedSpeech(
        original_text=result.text,
        translated_text=translation,
        audio=synthesize(translation, target),
    )

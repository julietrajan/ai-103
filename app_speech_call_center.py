"""Run: python -m streamlit run app_speech_call_center.py"""

from azure.core.exceptions import AzureError
import streamlit as st

from speech_call_center import (
    LANGUAGES,
    MAX_AUDIO_SECONDS,
    SAMPLE_CALLER,
    SpeechDemoError,
    speech_endpoint,
    synthesize,
    translate_audio,
)


def clear_turn(key: str) -> None:
    st.session_state.pop(key, None)


def render_turn(key: str, source: str, target: str) -> None:
    if key not in st.session_state:
        return
    original_audio, result = st.session_state[key]
    st.markdown(f"**Recognized {source}**")
    st.write(result.original_text)
    st.markdown(f"**Translated {target}**")
    st.write(result.translated_text)
    if original_audio is not None:
        st.caption(f"Customer-care agent speaks {source}")
        st.audio(original_audio, format="audio/wav")
    st.caption(f"Listener hears {target} - press Play")
    st.audio(result.audio, format="audio/wav")


def process_turn(key: str, source: str, target: str, audio: bytes | None) -> None:
    clear_turn(key)
    try:
        with st.spinner(f"Translating {source} to {target} and generating speech..."):
            sample_audio = None
            if audio is None:
                sample_audio = synthesize(LANGUAGES[source].sample_reply, source)
                audio = sample_audio
            result = translate_audio(audio, source, target)
    except (ValueError, SpeechDemoError) as error:
        st.error(str(error))
    except (AzureError, RuntimeError):
        st.error(
            "Azure Speech could not complete the request. Check az login, Speech SDK setup, "
            "resource-level Speech permissions, and network access. No fallback audio was generated."
        )
    else:
        st.session_state[key] = (sample_audio, result)


def main() -> None:
    st.set_page_config(page_title="Multilingual call center", layout="wide")
    st.title("Multilingual call center")
    st.caption("Speak English. Customer care speaks another language. Hear the reply in English.")

    with st.sidebar:
        language = st.selectbox(
            "Customer-care agent language",
            [name for name in LANGUAGES if name != "English"],
            key="speech_agent_language",
        )
        st.write("Caller language: **English (US)**")
        st.caption("Azure Speech Translation + neural text-to-speech. No LLM is used.")
        st.caption("Speech endpoint of the same Foundry resource:")
        try:
            st.code(speech_endpoint(), language=None)
        except ValueError as error:
            st.error(str(error))
        st.caption("Uses the existing Foundry resource and az login. No API key is stored.")
        st.info("Use headphones to avoid recording the translated playback.")
    if st.session_state.get("speech_previous_language") != language:
        clear_turn("speech_caller_turn")
        clear_turn("speech_agent_turn")
        st.session_state["speech_previous_language"] = language

    st.info(
        f"Turn-by-turn demo, not a live phone connection. Record one short sentence "
        f"(maximum {MAX_AUDIO_SECONDS} seconds); recognition stops at the first utterance. "
        "Allow microphone access in your browser."
    )
    caller, agent = st.columns(2)
    with caller:
        st.subheader(f"1. You: English -> {language}")
        st.caption(f"Try saying: {SAMPLE_CALLER}")
        recording = st.audio_input(
            "Record your English question",
            key=f"speech_caller_audio_{language}",
            on_change=clear_turn,
            args=("speech_caller_turn",),
        )
        if st.button("Translate my question", disabled=recording is None):
            if recording is not None:
                process_turn("speech_caller_turn", "English", language, recording.getvalue())
        render_turn("speech_caller_turn", "English", language)

    with agent:
        st.subheader(f"2. Customer care: {language} -> English")
        mode = st.radio(
            "Reply mode",
            ["Sample reply (one-person demo)", "Record a reply"],
            key="speech_reply_mode",
            on_change=clear_turn,
            args=("speech_agent_turn",),
        )
        if mode == "Sample reply (one-person demo)":
            st.caption(
                f"A fixed {language} reply is spoken by Azure, then its actual audio is "
                "recognized, translated, and spoken in English. It is not an AI-generated answer."
            )
            st.write(LANGUAGES[language].sample_reply)
            if st.button(f"Generate {language} reply and let me hear English"):
                process_turn("speech_agent_turn", language, "English", None)
        else:
            reply = st.audio_input(
                f"Record customer care speaking {language}",
                key=f"speech_agent_audio_{language}",
                on_change=clear_turn,
                args=("speech_agent_turn",),
            )
            if st.button("Let me hear the reply in English", disabled=reply is None):
                if reply is not None:
                    process_turn("speech_agent_turn", language, "English", reply.getvalue())
        render_turn("speech_agent_turn", language, "English")
    st.caption(
        "Recordings are sent to your Azure resource for processing. This demo keeps results "
        "only in the current Streamlit session, does not save audio files, and does not enable "
        "Speech content logging. Use fictional examples; translations can contain errors."
    )


if __name__ == "__main__":
    main()

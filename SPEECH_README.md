# Multilingual call-center Speech demo

**Scenario:** You speak English. The customer-care agent hears a translation in
their selected language. They reply in that language, but you hear English.
This standalone Streamlit app uses Azure Speech Translation followed by neural
text-to-speech, without an LLM or a new Azure resource.

## Run

Use the Python environment that runs the other demos:

```powershell
python -m pip install "azure-cognitiveservices-speech>=1.47,<2" azure-identity python-dotenv "streamlit>=1.47"
az login
python -m streamlit run app_speech_call_center.py
```

The app reuses `FOUNDRY_PROJECT_ENDPOINT` from the existing `.env`. It strips the
`/api/projects/<project>` path and uses **the Speech endpoint of the same Foundry
resource**, with `AzureCliCredential` and the Speech SDK's `token_credential` support.
For a `<resource>.services.ai.azure.com` project host this endpoint is
`https://<resource>.cognitiveservices.azure.com`. The resource's advertised Speech
endpoint was verified through Azure resource metadata: Speech Translation needs
this hostname even when synthesis works on the Foundry hostname.
It does not use or require an API key, resource ID, region setting, or model
deployment. The resource must support Speech; your signed-in identity needs
resource-level Speech data-plane permissions, such as **Cognitive Services Speech
User**. Project-only access might not suffice.

## Demonstrate it

1. Select the customer-care agent's language: **Hindi, Tamil, Telugu, Spanish,
   French, German, or Japanese**. The caller side stays English.
2. Allow browser microphone access. In the left panel, record:
   "I cannot sign in to my account, can you help me reset my password?"
3. Stop recording, then select **Translate my question**. Show both transcripts
   and play the translated audio that the customer-care agent would hear.
4. In the right panel, keep **Sample reply (one-person demo)** selected and
   generate the reply. Play the agent's native-language audio, then the
   **English** audio that you, the caller, would hear.
5. To use a second speaker instead, select **Record a reply**, record them in the
   selected language, and select **Let me hear the reply in English**.
6. Switch languages to demonstrate another pairing. Old results are cleared.

The sample reply is a fixed password-reset response, not an intelligent answer
to arbitrary questions. Azure synthesizes its native-language audio and then
actually processes that audio through Speech Translation before synthesizing
the English playback. It is not a hardcoded English translation.

## Boundaries and troubleshooting

- This is a **short, turn-by-turn demo**, not simultaneous interpretation,
  telephony, speaker diarization, or a connected customer-care system.
- Record one sentence in at most 20 seconds. Single-utterance recognition stops
  at the first utterance; long recordings or pauses can leave later speech out.
- Use headphones to prevent playback from entering your microphone.
- Browser recording requires localhost or HTTPS and microphone permission.
  Streamlit's recorder supplies 16 kHz, mono, 16-bit WAV. Other formats are
  rejected rather than being misinterpreted as raw PCM.
- The SDK plays no sound on the server: all audio is returned to the browser.
  Press Play in each player; browser autoplay is not required.
- Check `az login`, resource-level Speech permissions, supported Speech
  availability, and network access if a service request fails. The application
  shows a failure rather than substituting fake audio or an untranslated reply.
- Audio and transcripts are processed by Azure and held in the local Streamlit
  session; the app writes no audio files and does not enable Speech content
  logging. This is not a blanket guarantee about Azure infrastructure retention.
  Use fictional conversations and review translations for errors.
- `AzureCliCredential` is local-development authentication only. A hosted
  production application needs managed identity, user authentication, consent,
  retention controls, and a streaming/telephony design.

## Offline tests

```powershell
python -m unittest test_speech_call_center
```

References:
[Speech translation](https://learn.microsoft.com/azure/ai-services/speech-service/how-to-translate-speech)
and [keyless Speech authentication](https://learn.microsoft.com/azure/ai-services/speech-service/how-to-configure-azure-ad-auth?pivots=programming-language-python).

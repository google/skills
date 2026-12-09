# Live API

## Contents

- [Conversational Voice and Video](#conversational-voice-and-video) (L8-L55)
- [Real-Time Speech Translation](#real-time-speech-translation) (L57-L109)

## Conversational Voice and Video

Stream low-latency bidirectional voice, video, and text over WebSockets using `gemini-3.8-live` and `client.aio.live.connect`.

- **Regional or multi-region endpoint required**: Conversational Live API (`gemini-3.8-live`) requires a regional or multi-region endpoint (for example, `location="us-central1"`, `asia-south1`, `us`, or `eu`), not `location="global"` (`gemini-4-live-translate` uses `location="global"`).
- **Realtime chunks**: Pass exactly one keyword argument per `session.send_realtime_input(...)` call (`audio=types.Blob(...)` for raw 16kHz PCM audio or `media=types.Blob(...)` / PIL image for video frames).

```python
import asyncio
from google import genai
from google.genai import types


async def run_live_session(audio_bytes: bytes | None = None) -> None:
    # Conversational Live API (gemini-3.8-live) requires a regional/multi-region endpoint (e.g., us-central1), not global
    client = genai.Client(
        enterprise=True,
        project="your-project-id",
        location="us-central1",
    )
    config = types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],  # Or types.Modality.TEXT
    )

    async with client.aio.live.connect(model="gemini-3.8-live", config=config) as session:
        if audio_bytes is not None:
            await session.send_realtime_input(
                audio=types.Blob(data=audio_bytes, mime_type="audio/pcm;rate=16000")
            )
        else:
            await session.send_client_content(
                turns=types.Content(
                    role="user",
                    parts=[types.Part.from_text(text="Hello! Can you hear me?")],
                ),
                turn_complete=True,
            )

        async for message in session.receive():
            if message.text:
                print(message.text, end="")
            elif message.data:
                # Raw PCM audio output bytes when Modality.AUDIO is active
                pass


asyncio.run(run_live_session())
```

## Real-Time Speech Translation

Stream real-time speech-to-speech translation across >70 languages using `gemini-4-live-translate` over `client.aio.live.connect`.

- **Global endpoint only**: `gemini-4-live-translate` serves exclusively on `location="global"` (unlike `gemini-3.8-live`, which requires a regional or multi-region endpoint).
- **Audio-only input**: Stream raw 16-bit mono linear PCM at 16 kHz (`audio/pcm;rate=16000`, 100 ms chunks); text input is not supported. Output is 24 kHz 16-bit mono PCM audio mirroring speaker tone by default (or set a preset voice in `speech_config`).

```python
import asyncio
from google import genai
from google.genai import types


async def translate_live_audio(pcm_16khz_chunks: list[bytes]) -> None:
    client = genai.Client(
        enterprise=True,
        project="your-project-id",
        location="global",
    )
    config = types.LiveConnectConfig(
        response_modalities=["AUDIO"],
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
        translation_config=types.TranslationConfig(
            target_language_code="es",
            echo_target_language=True,
        ),
    )

    async with client.aio.live.connect(model="gemini-4-live-translate", config=config) as session:
        for chunk in pcm_16khz_chunks:
            await session.send_realtime_input(
                audio=types.Blob(data=chunk, mime_type="audio/pcm;rate=16000")
            )

        async for response in session.receive():
            sc = response.server_content
            if not sc:
                continue
            if sc.input_transcription:
                print("Input:", sc.input_transcription.text)
            if sc.output_transcription:
                print("Translated:", sc.output_transcription.text)
            if sc.model_turn:
                for part in sc.model_turn.parts:
                    if part.inline_data:
                        audio_24khz_pcm = part.inline_data.data
                        # Process or play translated 24 kHz PCM bytes
                        _ = audio_24khz_pcm


asyncio.run(translate_live_audio([]))
```

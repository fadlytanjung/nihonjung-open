"""Gemini Live — realtime speech-to-speech sessions for the AI Tutor (ADR-020, spec 004c).

The **only** module that imports the Live SDK (the amendment to ADR-015). It turns the provider's
wire messages into a handful of our own event types and exposes a small `LiveSession` interface,
so the relay (`tutor_live_service.py`) can be tested with a fake and the provider can be swapped.

Audio: 16 kHz PCM16 in, 24 kHz PCM16 out. The model decides turn ends itself (automatic activity
detection, low end-of-speech sensitivity, a silence window we choose).
"""
from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Protocol

from app.core.config import get_settings

log = logging.getLogger(__name__)

OUT_RATE = 24_000  # Hz, PCM16 mono — what the model sends
IN_RATE = 16_000   # Hz, PCM16 mono — what we send


@dataclass(frozen=True)
class AudioOut:
    data: bytes


@dataclass(frozen=True)
class LearnerText:
    """A piece of the transcript of what the learner is saying."""

    text: str


@dataclass(frozen=True)
class TutorText:
    """A piece of the transcript of what the model is saying."""

    text: str


@dataclass(frozen=True)
class Interrupted:
    """The learner spoke over the model; it stopped generating. Clear playback."""


@dataclass(frozen=True)
class TurnComplete:
    pass


@dataclass(frozen=True)
class Usage:
    prompt_tokens: int
    response_tokens: int


@dataclass(frozen=True)
class GoingAway:
    """The provider will close this connection soon."""


LiveEvent = AudioOut | LearnerText | TutorText | Interrupted | TurnComplete | Usage | GoingAway


class LiveSession(Protocol):
    async def send_audio(self, pcm16: bytes) -> None: ...
    async def send_cue(self, text: str) -> None:
        """Text the model answers aloud at once (greeting, check-in, wrap-up, hint)."""

    async def send_note(self, text: str) -> None:
        """Context the model should take in silently (it must not answer it)."""

    async def activity_start(self) -> None:
        """The learner started talking (manual turns). Interrupts the model if it is speaking."""

    async def activity_end(self) -> None:
        """The learner's turn is over (manual turns); the model answers."""

    def events(self) -> AsyncIterator[LiveEvent]: ...
    async def close(self) -> None: ...


class GeminiLiveSession:
    def __init__(self, cm, session) -> None:
        self._cm, self._s = cm, session

    async def send_audio(self, pcm16: bytes) -> None:
        from google.genai import types

        await self._s.send_realtime_input(
            audio=types.Blob(data=pcm16, mime_type=f"audio/pcm;rate={IN_RATE}")
        )

    async def send_cue(self, text: str) -> None:
        await self._s.send_realtime_input(text=text)

    async def send_note(self, text: str) -> None:
        await self._s.send_client_content(
            turns=[{"role": "user", "parts": [{"text": text}]}], turn_complete=False
        )

    async def activity_start(self) -> None:
        from google.genai import types

        await self._s.send_realtime_input(activity_start=types.ActivityStart())

    async def activity_end(self) -> None:
        from google.genai import types

        await self._s.send_realtime_input(activity_end=types.ActivityEnd())

    async def events(self) -> AsyncIterator[LiveEvent]:
        while True:  # `receive()` ends at each turn_complete; keep reading the next turn
            got_any = False
            async for r in self._s.receive():
                got_any = True
                if getattr(r, "go_away", None):
                    yield GoingAway()
                if r.usage_metadata:
                    u = r.usage_metadata
                    yield Usage(
                        int(getattr(u, "prompt_token_count", 0) or 0),
                        int(getattr(u, "response_token_count", 0) or 0),
                    )
                sc = r.server_content
                if not sc:
                    continue
                if sc.interrupted:
                    yield Interrupted()
                if sc.input_transcription and sc.input_transcription.text:
                    yield LearnerText(sc.input_transcription.text)
                if sc.model_turn:
                    for part in sc.model_turn.parts or []:
                        if part.inline_data and part.inline_data.data:
                            yield AudioOut(part.inline_data.data)
                if sc.output_transcription and sc.output_transcription.text:
                    yield TutorText(sc.output_transcription.text)
                if sc.turn_complete:
                    yield TurnComplete()
            if not got_any:  # the stream ended without a message → the connection is gone
                return

    async def close(self) -> None:
        try:
            await self._cm.__aexit__(None, None, None)
        except Exception:  # noqa: BLE001 — closing a dead socket must not raise into teardown
            log.debug("live session close failed", exc_info=True)


async def connect_live(*, instruction: str, silence_ms: int, manual_turns: bool = False,
                       model: str | None = None, voice: str | None = None) -> LiveSession:
    """Open a session. Raises on any failure — the caller reports `live_unavailable`.

    The transcriber's language cannot be set here: `language_codes` is rejected outside Google's
    enterprise platform ("only supported in Gemini Enterprise Agent Platform mode"). So the
    learner's transcript is auto-detected and can come back in the wrong language or romanised
    (2026-11-16 session: German, "Con banh wa"). The model itself hears the audio, so its replies
    are unaffected; what we *show* and analyse is guarded in `tutor_instruction.usable_corrections`.

    `manual_turns`: the model's detector is off and the caller marks each learner turn with
    `activity_start` / `activity_end` (spike 2026-11-17: the model then stays silent through a 3 s
    thinking pause, answers ~0.7 s after the turn is closed, and an `activity_start` while it
    speaks interrupts it in ~0.07 s). Otherwise `silence_ms` sets the model's own detector."""
    from google import genai
    from google.genai import types

    s = get_settings()
    client = genai.Client(api_key=s.gemini_api_key, http_options={"api_version": "v1beta"})
    config = types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        system_instruction=instruction,
        speech_config=types.SpeechConfig(
            voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice or s.tutor_live_voice)
            )
        ),
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
        realtime_input_config=types.RealtimeInputConfig(
            automatic_activity_detection=types.AutomaticActivityDetection(disabled=True)
        ) if manual_turns else types.RealtimeInputConfig(
            automatic_activity_detection=types.AutomaticActivityDetection(
                # Low start sensitivity: a listening sound (はい, うん) or a cough should not
                # cut the tutor off mid-sentence.
                start_of_speech_sensitivity=types.StartSensitivity.START_SENSITIVITY_LOW,
                end_of_speech_sensitivity=types.EndSensitivity.END_SENSITIVITY_LOW,
                silence_duration_ms=silence_ms,
            )
        ),
    )
    cm = client.aio.live.connect(model=model or s.tutor_live_model, config=config)
    session = await cm.__aenter__()
    return GeminiLiveSession(cm, session)

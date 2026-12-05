"""Google Cloud Speech-to-Text v2 — one-shot clips + realtime VAD streaming (ADR-019).

Transcription is a **standalone capability**, deliberately decoupled from any one feature: the
kanji recall loop, the speaking translator, and the AI tutor all reuse it. Keys never reach the
browser (ADR-004): the client streams PCM16 @16kHz to our WebSocket, which relays it here. Auth is
the shared GCP service account / ADC (`gcp_auth.py`).

Turn-taking is OURS, not Google's. Measured on chirp_2 (2026-10): Chirp streaming sends **no
interim results** — per utterance it emits SPEECH_ACTIVITY_BEGIN, then SPEECH_ACTIVITY_END about
0.7s after the speaker actually stopped, then ONE `is_final` result ~0.5s later. Its voice-activity
*timeouts* would close the stream. None of that maps onto "a segment ends after N seconds of
silence" (N = 1.1s for kanji recall, up to 3.0s for a beginner in the tutor), so
`RealtimeSttSession` runs **one short Google stream per utterance**: audio opens a stream lazily;
SPEECH_ACTIVITY_END arms a silence timer measured from the *speech-end offset Google reports*
(audio time, so Google's detection lag is absorbed, not added); a new BEGIN cancels it; when it
fires (or the caller commits) we half-close the stream, Google flushes the remaining results, and
the joined text is emitted as ONE `final`. The next audio frame opens a fresh stream. This also
sidesteps the 5-minute per-stream cap and the idle-audio timeout, and bills nothing between turns.

Hallucination guard: on pure silence / noise chirp_2 returns confident garbage ("はい。はい。",
"333-22-22-22") *without* any speech-activity event. A stream that never saw SPEECH_ACTIVITY_BEGIN
therefore yields a blank final, never text.
"""

from __future__ import annotations

import asyncio
import base64
import logging
from typing import Literal

from app.core.config import get_settings
from app.providers.gcp_auth import load_gcp_credentials

log = logging.getLogger(__name__)

# Supported transcription languages (kanji recall is "ja"; the translator picks others per turn).
LanguageCode = Literal["ja", "en", "id"]
_LOCALE = {"ja": "ja-JP", "en": "en-US", "id": "id-ID"}

# Google closes a stream after 5 min; rotate well before that so a long turn can't be cut mid-word.
_MAX_STREAM_SECS = 240.0
# Model-adaptation boost for caller keyterms (0–20). Nudges, doesn't force.
_KEYTERM_BOOST = 10.0


def _client(location: str):
    """Regional async client (grpc aio). STT v2 needs the regional endpoint for a regional
    recognizer — `global` uses the default host."""
    from google.api_core.client_options import ClientOptions
    from google.cloud.speech_v2 import SpeechAsyncClient

    creds = load_gcp_credentials()
    if location == "global":
        return SpeechAsyncClient(credentials=creds)
    return SpeechAsyncClient(
        credentials=creds,
        client_options=ClientOptions(api_endpoint=f"{location}-speech.googleapis.com"),
    )


def _language_codes(language: LanguageCode | None) -> list[str]:
    # None → language-agnostic recognition (the model infers the most prevalent language).
    return [_LOCALE.get(language, language)] if language else ["auto"]


def _adaptation(keyterms: list[str] | None):
    """Bias recognition toward expected vocabulary (a kanji's candidate readings, the tutor's warm
    vocab) in BOTH kana forms — a 訓 reading recorded as かさ and a 音 reading as サン both nudge
    recognition, the single biggest accuracy lever for very short, context-free utterances."""
    if not keyterms:
        return None
    from google.cloud.speech_v2 import types as t

    from app.utils.japanese import to_hiragana, to_katakana

    expanded: list[str] = []
    seen: set[str] = set()
    for term in keyterms:
        for variant in (term, to_hiragana(term), to_katakana(term)):
            if variant and variant not in seen:
                seen.add(variant)
                expanded.append(variant)
    phrases = [t.PhraseSet.Phrase(value=v, boost=_KEYTERM_BOOST) for v in expanded[:40]]
    return t.SpeechAdaptation(
        phrase_sets=[
            t.SpeechAdaptation.AdaptationPhraseSet(inline_phrase_set=t.PhraseSet(phrases=phrases))
        ]
    )


class GoogleStt:
    """One-shot Speech-to-Text: a whole clip (webm/mp4/wav/…) in, full transcript out."""

    def __init__(self, *, project: str, location: str, model_id: str) -> None:
        self.project = project
        self.location = location
        self.model_id = model_id
        self._client = None

    def _get_client(self):
        if self._client is None:
            self._client = _client(self.location)
        return self._client

    async def transcribe(
        self, audio_bytes: bytes, content_type: str, language: LanguageCode = "ja"
    ) -> tuple[str, dict]:
        """Transcribe a complete audio clip. Returns (text, metadata); "" for blank audio."""
        from google.cloud.speech_v2 import types as t

        try:
            resp = await self._get_client().recognize(
                recognizer=f"projects/{self.project}/locations/{self.location}/recognizers/_",
                config=t.RecognitionConfig(
                    auto_decoding_config=t.AutoDetectDecodingConfig(),
                    language_codes=_language_codes(language),
                    model=self.model_id,
                    features=t.RecognitionFeatures(enable_automatic_punctuation=True),
                ),
                content=audio_bytes,
            )
            text = " ".join(
                r.alternatives[0].transcript for r in resp.results if r.alternatives
            ).strip()
            metadata = {"language": language, "model": self.model_id, "content_type": content_type}
            log.info(
                "STT one-shot: %d chars, lang=%s, model=%s", len(text), language, self.model_id
            )
            return text, metadata
        except Exception as e:
            log.error("STT transcription failed: %s", e, exc_info=True)
            raise


class _Stream:
    """State of ONE Google stream (= one utterance). Kept per stream, not per session, so a stream
    still draining after a commit can't see the next utterance's state."""

    __slots__ = (
        "audio",
        "opened_at",
        "sent_secs",
        "committed",
        "interim",
        "speech_begin",
        "speech_seen",
        "in_speech",
    )

    def __init__(self, now: float) -> None:
        self.audio: asyncio.Queue[bytes | None] = asyncio.Queue()
        self.opened_at = now
        self.sent_secs = 0.0  # audio time fed so far (PCM16 mono 16k: 32000 bytes/s)
        self.committed: list[str] = []  # is_final texts so far
        self.interim = ""  # current non-final hypothesis
        self.speech_begin: float | None = None
        self.speech_seen = False  # any SPEECH_ACTIVITY_BEGIN → the text is real speech
        self.in_speech = False  # between BEGIN and END

    def text(self) -> str:
        if not self.speech_seen:
            return ""  # hallucination guard (module docstring)
        joined = " ".join(p for p in self.committed if p).strip()
        return joined or self.interim.strip()


class RealtimeSttSession:
    """A live transcription session: PCM16 frames in, `partial` / `final` / `error` events out.

    Event shapes on `events` (the WebSocket route drains and forwards them to the browser):

        {"type": "partial", "text": str}   # interim hypothesis, may change
        {"type": "final",   "text": str}   # one utterance, ended by silence or `commit()`
        {"type": "error",   "message": str}

    Internally one Google stream per utterance (module docstring). The silence timer is wall-clock
    from the last sign of speech (a SPEECH_ACTIVITY_END event or a transcript update), so it fires
    whether or not the client keeps streaming silence.
    """

    def __init__(
        self,
        client,
        *,
        recognizer: str,
        model_id: str,
        language: LanguageCode | None,
        keyterms: list[str] | None,
        vad_silence_secs: float,
        min_speech_ms: int,
    ) -> None:
        self._client = client
        self._recognizer = recognizer
        self._model_id = model_id
        self._language = language
        self._keyterms = keyterms
        self._vad_secs = vad_silence_secs
        self._min_speech_ms = min_speech_ms
        self.events: asyncio.Queue[dict] = asyncio.Queue()
        self._loop = asyncio.get_running_loop()
        self._closed = False
        self._cur: _Stream | None = None  # the stream accepting audio right now
        self._tasks: set[asyncio.Task] = set()
        self._timer: asyncio.TimerHandle | None = None

    # ── public API ──────────────────────────────────────────────────────────────────────────────
    async def send_audio(self, audio_base64: str) -> None:
        if self._closed:
            return
        if self._cur is not None and self._loop.time() - self._cur.opened_at > _MAX_STREAM_SECS:
            self._commit_now()  # rotate before Google's 5-minute cap cuts the stream
        if self._cur is None:
            self._open_stream()
        assert self._cur is not None
        raw = base64.b64decode(audio_base64)
        self._cur.sent_secs += len(raw) / 32000
        self._cur.audio.put_nowait(raw)

    async def commit(self) -> None:
        """End the current utterance now (manual stop / max-duration cap / silence timer). The
        stream is half-closed; Google flushes what it has and the `final` is emitted by the
        stream task. No-op when nothing is open (there's nothing to commit)."""
        self._commit_now()

    async def close(self) -> None:
        self._closed = True
        self._commit_now()
        if self._tasks:
            done, pending = await asyncio.wait(self._tasks, timeout=3.0)
            for t in pending:
                t.cancel()

    # ── stream lifecycle ────────────────────────────────────────────────────────────────────────
    def _open_stream(self) -> None:
        self._cur = _Stream(self._loop.time())
        task = asyncio.create_task(self._run_stream(self._cur))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def _commit_now(self) -> None:
        self._cancel_timer()
        if self._cur is not None:
            self._cur.audio.put_nowait(None)
            self._cur = None  # next frame opens a fresh stream while this one drains

    def _config(self):
        from google.cloud.speech_v2 import types as t

        return t.StreamingRecognitionConfig(
            config=t.RecognitionConfig(
                explicit_decoding_config=t.ExplicitDecodingConfig(
                    encoding=t.ExplicitDecodingConfig.AudioEncoding.LINEAR16,
                    sample_rate_hertz=16000,
                    audio_channel_count=1,
                ),
                language_codes=_language_codes(self._language),
                model=self._model_id,
                features=t.RecognitionFeatures(enable_automatic_punctuation=True),
                adaptation=_adaptation(self._keyterms),
            ),
            streaming_features=t.StreamingRecognitionFeatures(
                interim_results=True, enable_voice_activity_events=True
            ),
        )

    async def _run_stream(self, st: _Stream) -> None:
        from google.api_core import exceptions as gexc
        from google.cloud.speech_v2 import types as t

        async def requests():
            yield t.StreamingRecognizeRequest(
                recognizer=self._recognizer, streaming_config=self._config()
            )
            while True:
                chunk = await st.audio.get()
                if chunk is None:
                    return  # generator end = half-close → Google flushes final results
                yield t.StreamingRecognizeRequest(audio=chunk)

        try:
            responses = await self._client.streaming_recognize(requests=requests())
            async for resp in responses:
                self._handle(st, resp)
        except (gexc.OutOfRange, gexc.DeadlineExceeded) as e:
            # Google ended the stream itself (audio idle timeout / 5-min cap). Not an error for the
            # learner: keep whatever was recognised; the next frame opens a new stream.
            log.info("STT stream ended by server: %s", e)
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001 — surface upstream failures to the client
            log.warning("STT stream failed: %s", e, exc_info=True)
            self._put({"type": "error", "message": str(e)})
            self._forget(st)
            return
        text = st.text()
        # A committed stream (we half-closed it) always yields a terminal `final`, blank or not —
        # the WS route treats it as end-of-turn. A server-closed stream with nothing heard yields
        # nothing (the next frame just reopens).
        if st is self._cur and not text:
            self._forget(st)
            return
        self._put({"type": "final", "text": text})
        self._forget(st)

    def _forget(self, st: _Stream) -> None:
        if st is self._cur:  # server-side end: forget the dead stream
            self._cur = None
            self._cancel_timer()

    def _handle(self, st: _Stream, resp) -> None:
        """Fold one StreamingRecognizeResponse into the stream's state + emit partials."""
        from google.cloud.speech_v2 import types as t

        ev = resp.speech_event_type
        if ev == t.StreamingRecognizeResponse.SpeechEventType.SPEECH_ACTIVITY_BEGIN:
            st.speech_begin = resp.speech_event_offset.total_seconds()
            st.speech_seen = st.in_speech = True
            if st is self._cur:
                self._cancel_timer()  # speech resumed before the gate elapsed → keep the turn open
        elif ev == t.StreamingRecognizeResponse.SpeechEventType.SPEECH_ACTIVITY_END:
            st.in_speech = False
            end = resp.speech_event_offset.total_seconds()
            dur_ms = (end - st.speech_begin) * 1000 if st.speech_begin is not None else None
            # Speech-onset gate: a blip shorter than `min_speech_ms` (breath, click) with nothing
            # recognised yet doesn't start the end-of-turn countdown.
            if dur_ms is None or dur_ms >= self._min_speech_ms or st.committed or st.interim:
                # Count the gate from when the speaker actually stopped (audio time), not from
                # when Google told us — the audio already streamed past `end` is silence we heard.
                self._arm_timer(st, max(0.0, self._vad_secs - max(0.0, st.sent_secs - end)))
        for result in resp.results:
            if not result.alternatives:
                continue
            text = result.alternatives[0].transcript.strip()
            if result.is_final:
                if text:
                    st.committed.append(text)
                st.interim = ""
            elif text:
                st.interim = text
            if text and st.speech_seen:
                # The gate is armed by END (above); a result only arms it when none is pending and
                # the speaker is not mid-utterance — never cut a turn Google still hears as speech.
                if self._timer is None and not st.in_speech:
                    self._arm_timer(st, self._vad_secs)
                self._put(
                    {"type": "partial", "text": " ".join([*st.committed, st.interim]).strip()}
                )

    # ── silence timer ───────────────────────────────────────────────────────────────────────────
    def _arm_timer(self, st: _Stream, delay: float) -> None:
        if st is not self._cur:
            return  # a draining stream can't end the NEXT utterance
        self._cancel_timer()
        self._timer = self._loop.call_later(delay, self._commit_now)

    def _cancel_timer(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _put(self, event: dict) -> None:
        self.events.put_nowait(event)


class GoogleSttRealtime:
    """Opens realtime transcription sessions (streaming STT v2 + our silence-gated turn-taking)."""

    def __init__(
        self, *, project: str, location: str, model_id: str, vad_silence_secs: float = 0.8
    ) -> None:
        self.project = project
        self.location = location
        self.model_id = model_id
        self.vad_silence_secs = vad_silence_secs
        self._client = None

    def _get_client(self):
        if self._client is None:
            self._client = _client(self.location)
        return self._client

    async def connect(
        self,
        language: LanguageCode | None = "ja",
        keyterms: list[str] | None = None,
        *,
        vad_silence_secs: float | None = None,
        min_speech_ms: int = 50,
    ) -> RealtimeSttSession:
        """Open a session. `keyterms` biases recognition toward an expected vocabulary (model
        adaptation). `vad_silence_secs` overrides the default end-of-speech gate per call (the
        translator uses a longer one so mid-sentence pauses don't split a turn; the tutor adapts it
        to the learner's level). `min_speech_ms` is the speech-onset gate: kanji recall keeps it low
        (50ms) so a short kana word isn't dropped, a conversation raises it so breaths/clicks don't
        false-trigger a turn. `language=None` → language-agnostic recognition."""
        return RealtimeSttSession(
            self._get_client(),
            recognizer=f"projects/{self.project}/locations/{self.location}/recognizers/_",
            model_id=self.model_id,
            language=language,
            keyterms=keyterms,
            vad_silence_secs=vad_silence_secs or self.vad_silence_secs,
            min_speech_ms=min_speech_ms,
        )


def _project() -> str:
    s = get_settings()
    return s.google_speech_project or s.gcs_project


def get_google_stt() -> GoogleStt | None:
    s = get_settings()
    if not s.google_speech_enabled:
        return None
    return GoogleStt(
        project=_project(), location=s.google_stt_location, model_id=s.google_stt_model
    )


def get_google_stt_realtime() -> GoogleSttRealtime | None:
    s = get_settings()
    if not s.google_speech_enabled:
        return None
    return GoogleSttRealtime(
        project=_project(),
        location=s.google_stt_location,
        model_id=s.google_stt_model,
        vad_silence_secs=s.stt_vad_silence_secs,
    )

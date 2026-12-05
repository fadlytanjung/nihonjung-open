"""RealtimeSttSession turns Google STT v2 streaming responses into our `partial`/`final` events.

Turn-taking is ours (one Google stream per utterance, a silence timer decides the end), so these
guard the tricky bits: finals are joined across Google's own endpointing, the silence gate commits
by half-closing the stream, a manual commit flushes, the next frame opens a fresh stream, a
server-ended stream with nothing heard is silent, and errors map to the error shape. No network:
the Google async client is a fake whose streaming_recognize yields scripted responses.
"""
import asyncio
import base64
from datetime import timedelta

import pytest
from google.cloud.speech_v2 import types as t

from app.providers.google_stt import RealtimeSttSession

B64 = base64.b64encode(b"\x00" * 3200).decode()
EV = t.StreamingRecognizeResponse.SpeechEventType


def _result(text: str, final: bool) -> t.StreamingRecognizeResponse:
    return t.StreamingRecognizeResponse(
        results=[t.StreamingRecognitionResult(
            alternatives=[t.SpeechRecognitionAlternative(transcript=text)], is_final=final,
        )]
    )


def _event(kind, secs: float) -> t.StreamingRecognizeResponse:
    return t.StreamingRecognizeResponse(speech_event_type=kind, speech_event_offset=timedelta(seconds=secs))


class FakeClient:
    """Each `streaming_recognize` call consumes the request iterator (so the half-close is observed)
    and yields the next scripted response list. `fail` raises mid-stream instead."""

    def __init__(self, scripts: list[list], *, fail: Exception | None = None) -> None:
        self.scripts = scripts
        self.fail = fail
        self.streams = 0
        self.audio_chunks: list[int] = []

    async def streaming_recognize(self, *, requests):
        self.streams += 1
        script = self.scripts.pop(0) if self.scripts else []
        chunks = 0
        first = await anext(requests)  # config request
        assert first.streaming_config.streaming_features.interim_results
        fail = self.fail

        async def responses():
            nonlocal chunks
            for r in script:
                yield r
            if fail:
                raise fail
            # emulate the server: finals arrive only after we half-close (drain the requests)
            async for _ in requests:
                chunks += 1
            self.audio_chunks.append(chunks)
            yield _result("committed-after-close", True) if script == ["<flush>"] else t.StreamingRecognizeResponse()

        return responses()


BEGIN = _event(EV.SPEECH_ACTIVITY_BEGIN, 0.1)  # chirp emits this for any real speech…
END = _event(EV.SPEECH_ACTIVITY_END, 0.9)  # …and this when it ends (before the final result)


def _session(client, **kw) -> RealtimeSttSession:
    return RealtimeSttSession(
        client, recognizer="projects/p/locations/l/recognizers/_", model_id="m",
        language=kw.pop("language", "ja"), keyterms=None,
        vad_silence_secs=kw.pop("vad", 0.15), min_speech_ms=kw.pop("min_speech_ms", 50),
    )


async def _drain(session, n: int, timeout: float = 2.0) -> list[dict]:
    out = []
    for _ in range(n):
        out.append(await asyncio.wait_for(session.events.get(), timeout=timeout))
    return out


@pytest.mark.asyncio
async def test_partials_then_silence_timer_commits_one_final():
    client = FakeClient([[BEGIN, _result("く", False), END, _result("くち", True)]])
    s = _session(client)
    await s.send_audio(B64)
    events = await _drain(s, 3)
    assert events[0] == {"type": "partial", "text": "く"}
    assert events[1] == {"type": "partial", "text": "くち"}
    assert events[2] == {"type": "final", "text": "くち"}  # silence gate elapsed → half-close → final
    assert client.streams == 1
    await s.close()


@pytest.mark.asyncio
async def test_google_endpointing_is_joined_until_our_silence_gate():
    """Google splits "ひ … と" into two finals; we still emit ONE turn."""
    client = FakeClient([[BEGIN, _result("ひ", True), END, _result("と", True)]])
    s = _session(client, vad=0.2)
    await s.send_audio(B64)
    events = await _drain(s, 3)
    assert events[-1] == {"type": "final", "text": "ひ と"}
    assert events[1] == {"type": "partial", "text": "ひ と"}
    await s.close()


@pytest.mark.asyncio
async def test_manual_commit_flushes_and_next_audio_opens_new_stream():
    client = FakeClient([[BEGIN, _result("はい", False)], [BEGIN, _result("second", True)]])
    s = _session(client, vad=10.0)  # the gate never fires; the caller commits
    await s.send_audio(B64)
    await s.send_audio(B64)
    assert (await _drain(s, 1))[0]["type"] == "partial"
    await s.commit()
    assert (await _drain(s, 1))[0] == {"type": "final", "text": "はい"}  # interim promoted on flush
    assert client.audio_chunks == [2]
    await s.send_audio(B64)
    await asyncio.sleep(0)  # let the new stream task start
    assert client.streams == 2
    await s.commit()
    assert (await _drain(s, 2))[-1] == {"type": "final", "text": "second"}
    await s.close()


@pytest.mark.asyncio
async def test_speech_activity_end_arms_gate_and_begin_cancels_it():
    client = FakeClient([[BEGIN, _result("こん", False), _event(EV.SPEECH_ACTIVITY_END, 1.0),
                          _event(EV.SPEECH_ACTIVITY_BEGIN, 1.1), _result("こんにちは", True),
                          _event(EV.SPEECH_ACTIVITY_END, 2.0)]])
    s = _session(client, vad=0.2)
    await s.send_audio(B64)
    events = await _drain(s, 3)
    assert [e["type"] for e in events] == ["partial", "partial", "final"]
    assert events[-1]["text"] == "こんにちは"
    await s.close()


@pytest.mark.asyncio
async def test_short_blip_below_min_speech_does_not_end_turn():
    client = FakeClient([[_event(EV.SPEECH_ACTIVITY_BEGIN, 0.10), _event(EV.SPEECH_ACTIVITY_END, 0.15)]])
    s = _session(client, vad=0.1, min_speech_ms=350)
    await s.send_audio(B64)
    await asyncio.sleep(0.4)
    assert s.events.empty(), "a 50ms click must not commit a (blank) turn"
    await s.close()
    assert (await _drain(s, 1))[0] == {"type": "final", "text": ""}  # explicit close still terminates


@pytest.mark.asyncio
async def test_server_ended_idle_stream_is_silent_and_reopens():
    from google.api_core import exceptions as gexc

    client = FakeClient([[]], fail=gexc.OutOfRange("Audio Timeout Error"))
    s = _session(client)
    await s.send_audio(B64)
    await asyncio.sleep(0.05)
    assert s.events.empty()
    client.fail = None
    await s.send_audio(B64)  # a new stream, transparently
    await asyncio.sleep(0)
    assert client.streams == 2
    await s.close()


@pytest.mark.asyncio
async def test_upstream_error_maps_to_error_event():
    from google.api_core import exceptions as gexc

    client = FakeClient([[]], fail=gexc.PermissionDenied("speech.recognizers.recognize"))
    s = _session(client)
    await s.send_audio(B64)
    ev = (await _drain(s, 1))[0]
    assert ev["type"] == "error" and "recognize" in ev["message"]
    await s.close()


@pytest.mark.asyncio
async def test_gate_counts_from_googles_speech_end_offset():
    """Google reports END ~0.7s late. 1.0s of audio already streamed, speech ended at 0.2s → 0.8s
    of silence is already heard, so a 0.5s gate must fire immediately (not 0.5s from now)."""
    client = FakeClient([[BEGIN, _event(EV.SPEECH_ACTIVITY_END, 0.2), _result("はい", True)]])
    s = _session(client, vad=0.5)
    for _ in range(10):  # 10 × 3200 bytes = 1.0s of PCM16 @16kHz
        await s.send_audio(B64)
    t0 = asyncio.get_running_loop().time()
    events = await _drain(s, 2)
    assert events[-1] == {"type": "final", "text": "はい"}
    assert asyncio.get_running_loop().time() - t0 < 0.3, "gate should not wait a full extra 0.5s"
    await s.close()


@pytest.mark.asyncio
async def test_text_without_any_speech_activity_is_discarded():
    """chirp_2 hallucinates on silence ('はい。はい。', digit runs) without ever emitting a
    SPEECH_ACTIVITY_BEGIN — such a stream must not become a learner turn."""
    client = FakeClient([[_result("333-22-22-22", True)]])
    s = _session(client, vad=0.1)
    await s.send_audio(B64)
    await asyncio.sleep(0.3)
    assert s.events.empty(), "no partial for hallucinated text"
    await s.commit()
    assert (await _drain(s, 1))[0] == {"type": "final", "text": ""}
    await s.close()


@pytest.mark.asyncio
async def test_blank_manual_commit_emits_blank_final():
    client = FakeClient([[]])
    s = _session(client)
    await s.send_audio(B64)
    await s.commit()
    assert (await _drain(s, 1))[0] == {"type": "final", "text": ""}
    await s.close()

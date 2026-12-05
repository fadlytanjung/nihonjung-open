"""Provider tests for Google TTS (Chirp 3 HD) — the guarantees the AI Tutor's latency relies on.

1. Synthesis never blocks the event loop (async grpc client; a concurrent ticker keeps advancing).
2. `use_cache=False` skips the GCS read+write entirely (conversational clauses are unique +
   ephemeral, so the round-trip is pure latency / always a 404 miss).
3. The voice follows the requested language (translator speaks EN/ID in matching voices) and the
   pace curve speeds up single morae.

No network, no creds: the Google client is replaced with a fake.
"""
import asyncio
from types import SimpleNamespace

from app.providers.google_tts import GoogleTts

VOICES = {"ja": "ja-JP-Chirp3-HD-Kore", "en": "en-US-Chirp3-HD-Kore", "id": "id-ID-Chirp3-HD-Kore"}


class _FakeClient:
    def __init__(self, delay: float = 0.0) -> None:
        self.delay = delay
        self.calls: list[dict] = []

    async def synthesize_speech(self, *, input, voice, audio_config):  # noqa: A002 — SDK kwarg name
        self.calls.append({"text": input.text, "voice": voice.name, "lang": voice.language_code,
                           "rate": audio_config.speaking_rate})
        await asyncio.sleep(self.delay)
        return SimpleNamespace(audio_content=b"AUDIO")


async def test_synthesize_does_not_block_event_loop(monkeypatch):
    tts = GoogleTts(voices=VOICES, use_gcs=False)
    client = _FakeClient(delay=0.2)
    monkeypatch.setattr(tts, "_get_client", lambda: client)

    ticks = 0

    async def ticker() -> None:
        nonlocal ticks
        for _ in range(60):
            await asyncio.sleep(0.01)
            ticks += 1

    t = asyncio.create_task(ticker())
    await asyncio.sleep(0)
    data, cache_hit, _key = await tts.synthesize("こんにちは")
    ticks_during_synth = ticks
    await t

    assert data == b"AUDIO" and cache_hit is False
    assert ticks_during_synth >= 5, f"event loop was blocked during synthesis (ticks={ticks_during_synth})"


async def test_synthesize_skips_gcs_when_cache_disabled(monkeypatch):
    """`use_cache=False` does NO GCS read/write; `use_cache=True` still uses the cache (read→miss→upload)."""
    tts = GoogleTts(voices=VOICES, use_gcs=True)
    monkeypatch.setattr(tts, "_get_client", lambda: _FakeClient())
    calls: list[str] = []

    class FakeGcs:
        async def signed_url(self, *_a, **_k):
            calls.append("signed_url")
            raise RuntimeError("no network in tests")  # forces the cache-miss fall-through

        async def upload(self, *_a, **_k):
            calls.append("upload")

    tts.gcs = FakeGcs()  # type: ignore[assignment]

    data, cache_hit, _ = await tts.synthesize("ephemeral clause", use_cache=False)
    assert data == b"AUDIO" and cache_hit is False
    assert calls == [], "tutor path must not touch GCS at all"

    await tts.synthesize("cacheable reading", use_cache=True)
    assert calls == ["signed_url", "upload"], "cached path reads then writes GCS"


async def test_voice_follows_language_and_pace_curve(monkeypatch):
    tts = GoogleTts(voices=VOICES, use_gcs=False)
    client = _FakeClient()
    monkeypatch.setattr(tts, "_get_client", lambda: client)

    await tts.synthesize("ほん")  # default = ja
    await tts.synthesize("Where is the station?", language="en")
    await tts.synthesize("Di mana stasiun?", language="id")
    await tts.synthesize("て", language="xx")  # unknown → JA voice

    assert [c["voice"] for c in client.calls] == [VOICES["ja"], VOICES["en"], VOICES["id"], VOICES["ja"]]
    assert [c["lang"] for c in client.calls] == ["ja-JP", "en-US", "id-ID", "ja-JP"]
    assert client.calls[0]["rate"] == 1.15  # two morae → brisk
    assert client.calls[1]["rate"] == 1.0  # a sentence → natural
    assert client.calls[3]["rate"] == 1.2  # one mora → brisker still


def test_cache_key_changes_with_voice_and_is_namespaced():
    a = GoogleTts(voices=VOICES, use_gcs=False)
    b = GoogleTts(voices={**VOICES, "ja": "ja-JP-Chirp3-HD-Leda"}, use_gcs=False)
    ka, kb = a._cache_key("ほん", a.voice_for("ja")), b._cache_key("ほん", b.voice_for("ja"))
    assert ka != kb and ka.startswith("tts/") and ka.endswith(".mp3")

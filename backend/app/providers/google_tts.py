"""Google Cloud Text-to-Speech (Chirp 3 HD) — pronunciation + spoken replies (doc 31 §6, ADR-019).

One provider for every spoken clip: kanji readings, lesson sentences, translator output, tutor
clauses. Auth is the shared GCP service account / ADC (`gcp_auth.py`) — no API key. Output is MP3
(what the FE's `<audio>` / `decodeAudioData` paths already play). Cached clips live in GCS under a
content hash so a repeated reading never re-bills.
"""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime

import httpx

from app.core.config import get_settings
from app.providers.gcp_auth import load_gcp_credentials
from app.providers.storage import GcsStorage

log = logging.getLogger(__name__)

# Ledger label (usage_events.model). The voice itself is per language; see `voice_for`.
MODEL_ID = "chirp3-hd"

Language = str  # "ja" | "en" | "id"
_LOCALE = {"ja": "ja-JP", "en": "en-US", "id": "id-ID"}


class GoogleTts:
    model_id = MODEL_ID

    def __init__(self, *, voices: dict[Language, str], use_gcs: bool = True) -> None:
        """`voices` maps our short language codes to full Chirp 3 HD voice names
        (e.g. {"ja": "ja-JP-Chirp3-HD-Kore"}). Unknown languages fall back to the JA voice."""
        self.voices = voices
        self.use_gcs = use_gcs
        self.gcs = GcsStorage() if use_gcs else None
        self._client = None

    def _get_client(self):
        """Lazy async client (grpc aio) so importing the module needs no creds/network."""
        if self._client is None:
            from google.cloud import texttospeech

            creds = load_gcp_credentials()
            self._client = texttospeech.TextToSpeechAsyncClient(credentials=creds)
        return self._client

    def voice_for(self, language: Language) -> str:
        return self.voices.get(language) or self.voices["ja"]

    @staticmethod
    def _speed_for(text: str) -> float:
        """Dynamic delivery pace (doc 31 §6.4). Short readings (one mora chain like て or ほん) drag
        at 1.0x, so speed them up; longer phrases stay natural. Chirp 3 HD accepts 0.25–2.0."""
        n = len(text.strip())
        if n <= 1:
            return 1.2
        if n <= 2:
            return 1.15
        if n <= 4:
            return 1.08
        return 1.0

    def _cache_key(self, text: str, voice: str) -> str:
        # Voice + pace are part of the audio identity — fold them into the hash so changing the
        # voice busts stale cached clips instead of serving the old one. Namespaced "google" so
        # nothing collides with clips from the previous provider.
        key = hashlib.sha256(f"google:{voice}:{self._speed_for(text)}:{text}".encode()).hexdigest()
        date_prefix = datetime.now().strftime("%Y_%m_%d")
        return f"tts/{date_prefix}/{key}.mp3"

    async def _synthesize(self, text: str, voice: str) -> bytes:
        from google.cloud import texttospeech

        locale = "-".join(voice.split("-")[:2])  # "ja-JP-Chirp3-HD-Kore" → "ja-JP"
        client = self._get_client()
        resp = await client.synthesize_speech(
            input=texttospeech.SynthesisInput(text=text),
            voice=texttospeech.VoiceSelectionParams(language_code=locale, name=voice),
            audio_config=texttospeech.AudioConfig(
                audio_encoding=texttospeech.AudioEncoding.MP3,
                speaking_rate=self._speed_for(text),
            ),
        )
        log.info("TTS synthesis: %d chars, voice=%s", len(text), voice)
        return bytes(resp.audio_content)

    async def synthesize(
        self,
        text: str,
        *,
        language: Language = "ja",
        gcs_key: str | None = None,
        use_cache: bool = True,
        voice: str | None = None,
    ) -> tuple[bytes, bool, str | None]:
        """Return (mp3_bytes, cache_hit, gcs_key).

        When `gcs_key` is given, that exact object is used for both the cache lookup and the upload
        — a **stable, date-independent** key (e.g. a translator turn's audio, which must stay
        fetchable on later days for history replay). Otherwise a content hash under *today's* date
        is used (the kanji reading cache). The returned key tells the caller where the clip lives
        so it can mint a signed URL for it later.

        `use_cache=False` skips the GCS read+write entirely — for **conversational** audio (the AI
        Tutor), where every clause is unique and ephemeral, the cache always misses, so the lookup
        (signed-url + GET 404) and the upload are pure latency on the critical path. The synthesis
        call is async (grpc aio), so it never blocks the event loop (doc 48 §"thinking too long").

        `voice` overrides the language's voice — exam dialogues need a male and a female speaker."""
        voice = voice or self.voice_for(language)  # an explicit voice (exam dialogues) wins
        key = gcs_key or self._cache_key(text, voice)
        cache = use_cache and self.use_gcs
        if cache and self.gcs:
            try:
                url = await self.gcs.signed_url(key, expiration=3600)
                async with httpx.AsyncClient(timeout=60.0) as client:
                    resp = await client.get(url)
                    if resp.status_code == 200:
                        return resp.content, True, key
            except Exception:  # noqa: BLE001 — cache is best-effort; fall through to synthesis
                pass

        try:
            data = await self._synthesize(text, voice)
        except Exception as e:
            log.error("TTS synthesis failed: %s", e, exc_info=True)
            raise

        if cache and self.gcs:
            try:
                await self.gcs.upload(key, data, "audio/mpeg")
            except Exception:  # noqa: BLE001 — a failed cache write must not fail the clip
                pass

        return data, False, key


def get_google_tts() -> GoogleTts | None:
    s = get_settings()
    if not s.google_speech_enabled:
        return None
    return GoogleTts(
        voices={
            "ja": s.google_tts_voice_ja,
            "en": s.google_tts_voice_en,
            "id": s.google_tts_voice_id,
        },
        use_gcs=bool(s.gcs_bucket),
    )


async def synthesize_pcm16(text: str, voice: str, sample_rate: int = 16000) -> bytes:
    """Raw PCM16 mono at `sample_rate` (the format the realtime STT consumes). Test/tooling helper:
    lets a live test drive STT with synthesized speech instead of a microphone."""
    from google.cloud import texttospeech

    client = texttospeech.TextToSpeechAsyncClient(credentials=load_gcp_credentials())
    resp = await client.synthesize_speech(
        input=texttospeech.SynthesisInput(text=text),
        voice=texttospeech.VoiceSelectionParams(
            language_code="-".join(voice.split("-")[:2]), name=voice
        ),
        audio_config=texttospeech.AudioConfig(
            audio_encoding=texttospeech.AudioEncoding.LINEAR16, sample_rate_hertz=sample_rate
        ),
    )
    return bytes(resp.audio_content)[44:]  # strip the WAV header

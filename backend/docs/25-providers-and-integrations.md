# backend/25 — Providers & Integrations

> The adapter layer: every external dependency (Gemini text, embeddings, Live voice, parser,
> storage) sits behind a narrow **interface** so impls are mockable in tests and swappable in
> prod (ADR-002/004/008/011/013). Nothing in `services/` or `routers/` imports a vendor SDK
> directly — only these providers do.

---

## 1. Why providers (the seam)

```mermaid
flowchart LR
    S[services] --> I[provider interfaces]
    I --> G[GeminiLLM]
    I --> EM[GeminiEmbedding]
    I --> V[GeminiLiveVoice]
    I --> P[LlamaParseProvider]
    I --> ST[GcsStorage]
    I -. test .-> M[fakes / recorded fixtures]
```

- **Single import boundary** for each vendor SDK → upgrades/replacements are contained.
- **Testability:** unit tests inject fakes; integration tests use `respx`-recorded responses
  ([`30-testing.md`](30-testing.md)).
- **Resilience:** retries/timeouts/fallback live in the provider, not the caller.

---

## 2. Interfaces

```python
# app/providers/base.py
from typing import Protocol
from app.jobs.pipeline.ir import ParsedDocument

class LLMProvider(Protocol):
    async def generate_grounded(self, *, question, context, ui_lang, system, escalate=False): ...
    async def structured(self, task, *, schema, system, content): ...

class EmbeddingProvider(Protocol):
    async def embed_query(self, text: str) -> list[float]: ...
    async def embed_chunks(self, chunks) -> list[list[float]]: ...

class VoiceProvider(Protocol):
    async def open_tutor_session(self, config: dict): ...        # speaking (doc 16)
    async def open_translation_session(self, direction, *, speak_target: bool): ...  # translator (doc 17)

class ParserProvider(Protocol):
    name: str
    version: str | None
    async def parse(self, raw: bytes, *, mime: str, source) -> ParsedDocument: ...   # ADR-013

class StorageProvider(Protocol):
    async def download(self, path: str) -> bytes: ...
    async def upload(self, path: str, data: bytes, *, content_type: str) -> str: ...
    async def signed_url(self, path: str, *, ttl_s: int = 600) -> str: ...
```

Concrete impls: `GeminiLLM` ([`23`](23-gemini-model-router-and-prompts.md)), `GeminiEmbedding`,
`GeminiLiveVoice` ([`48`](48-realtime-tutor-websocket.md)/[`17`](17-translator-websocket.md)),
`LlamaParseProvider` ([`19`](19-ingestion-parse-furigana.md)), `GcsStorage`.

---

## 3. Composition root

Built once at startup and stored on `app.state` (api) or the job context (ingest):

```python
# app/providers/__init__.py
from dataclasses import dataclass
from google import genai
from app.providers.llm import GeminiLLM
from app.providers.embeddings import GeminiEmbedding
from app.providers.voice import GeminiLiveVoice
from app.providers.parser_llamaparse import LlamaParseProvider
from app.providers.storage import GcsStorage

@dataclass
class Providers:
    llm: "LLMProvider"
    embeddings: "EmbeddingProvider"
    voice: "VoiceProvider"
    parser: "ParserProvider"
    storage: "StorageProvider"

def build_providers(settings) -> Providers:
    client = genai.Client(api_key=settings.gemini_api_key)
    return Providers(
        llm=GeminiLLM(client, settings),
        embeddings=GeminiEmbedding(client, settings),
        voice=GeminiLiveVoice(client, settings),
        parser=LlamaParseProvider(settings.llama_cloud_api_key) if settings.llama_cloud_api_key
               else _raise_missing("parser"),
        storage=GcsStorage(settings.gcs_bucket),
    )
```

Swapping a provider (e.g. a new parser per ADR-013, or the voice engine per ADR-019 — ElevenLabs →
Google Cloud Speech was exactly this: two new `providers/google_*.py` modules, callers untouched)
is a one-line change here — callers are untouched because they depend on the interface.

---

## 4. Integration catalog

| Integration | Provider | Auth | Failure mode | Notes |
|-------------|----------|------|--------------|-------|
| Gemini text/structured | `GeminiLLM` | `GEMINI_API_KEY` | retry→502 ([`23`](23-gemini-model-router-and-prompts.md) §4) | model router |
| Gemini embeddings | `GeminiEmbedding` | same | batch retry | MRL 1536 |
| Gemini Live audio | `GeminiLiveVoice` | same | drop→notify+resume | proxied (ADR-004) |
| LlamaParse | `LlamaParseProvider` | `LLAMA_CLOUD_API_KEY` | partial pages flagged | ingest-only; → IR (ADR-013) |
| GCS | `GcsStorage` | runtime SA | exception bubbles | raw + assets + backups |
| Google OAuth | `AuthService` ([`11`](11-auth-service.md)) | client id/secret | 401 | identity |
| Google Speech-to-Text v2 | `GoogleStt` / `GoogleSttRealtime` (`providers/google_stt.py`) | GCP SA / ADC via `gcp_auth.py` (`roles/speech.client`) | 503 when `GOOGLE_SPEECH_ENABLED=false`; stream error → `error` event | `chirp_2` in `asia-southeast1`; one stream per utterance (ADR-019) |
| Google Text-to-Speech | `GoogleTts` (`providers/google_tts.py`) | same SA / ADC | 503 when disabled; cache write failures swallowed | Chirp 3 HD voices per language; GCS clip cache (ADR-019) |

---

## 5. Testing the seam
- **Unit:** inject fakes implementing the Protocols — deterministic, no network.
- **Contract:** record real provider responses once (`respx`) and replay; a nightly job hits
  the live providers to detect upstream drift.
- **Eval:** RAG/translation quality eval sets run against the real `GeminiLLM`
  ([`30-testing.md`](30-testing.md)).

## 6. Open questions / to verify
- `google-genai` client surface for text + embeddings + Live in one client.
- LlamaParse async SDK + tier; whether to add a second `ParserProvider` (Gemini multimodal)
  as a fallback now or later.
- Whether voice/translator should be a distinct provider from text Gemini for independent
  scaling.

> Backend knowledge/AI core complete. Remaining backend: REST handlers
> ([`14`](14-rest-srs-reader.md)–[`15`](15-rest-library-admin-dashboard.md)),
> [`29-observability-and-cost.md`](29-observability-and-cost.md), [`30-testing.md`](30-testing.md).

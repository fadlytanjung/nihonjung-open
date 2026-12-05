# 02 — Tech Stack & Architecture Decisions

> Pinned versions plus the **ADRs** (Architecture Decision Records) behind each major
> choice. When a decision changes, append a new ADR rather than rewriting history.

---

## 1. Pinned stack (target versions)

> Versions are the intended floor at build start; lock exact versions in
> `pyproject.toml` / `package.json` and a lockfile. Verify latest stable before pinning
> (deep-research item).

### Backend
| Component | Package | Version (target) |
|-----------|---------|------------------|
| Language | Python | 3.12.x |
| Web framework | `fastapi` | ≥ 0.115 |
| ASGI server | `uvicorn[standard]` | ≥ 0.32 |
| Validation | `pydantic` + `pydantic-settings` | v2 (≥ 2.9) |
| DB driver | `asyncpg` | ≥ 0.30 |
| ORM / core | `sqlalchemy` | ≥ 2.0 (async) |
| Migrations | `alembic` | ≥ 1.13 |
| Vector client | `qdrant-client` | ≥ 1.12 |
| LLM SDK | `google-genai` | latest |
| SRS | `py-fsrs` | ≥ 4.x |
| Morphology | `fugashi` + `unidic-lite` (or `sudachipy`) | latest |
| Furigana | `jaconv` + JmdictFurigana data (kuroshiro on FE) | — |
| HTTP client | `httpx` | ≥ 0.27 |
| Parser fallback | `llama-cloud-services` (LlamaParse) | latest |
| Tests | `pytest`, `pytest-asyncio`, `respx`, `testcontainers` | latest |
| Lint/format/type | `ruff`, `mypy` | latest |

### Frontend
| Component | Package | Version (target) |
|-----------|---------|------------------|
| Framework | `react` + `react-dom` | 19.x |
| Build | `vite` | ≥ 6 |
| Language | `typescript` | ≥ 5.6 |
| Styling | `tailwindcss` | ≥ 4 |
| Routing | `react-router` | ≥ 7 |
| Server state | `@tanstack/react-query` | ≥ 5 |
| Client state | `zustand` | ≥ 5 |
| Forms | `react-hook-form` + `zod` | latest |
| i18n | `i18next` + `react-i18next` | latest |
| PWA | `vite-plugin-pwa` (Workbox) | latest |
| Offline store | `idb` | ≥ 8 |
| SRS | `ts-fsrs` | ≥ 4.x |
| Furigana render | `kuroshiro` + `kuroshiro-analyzer-kuromoji` | latest |
| Tests | `vitest`, `@testing-library/react`, `msw`, `@playwright/test` | latest |

---

## 2. ADRs

### ADR-001 — Qdrant Cloud for vectors, Postgres as system of record
**Status:** **Superseded by [ADR-018](#adr-018--vectors-live-in-postgres-pgvector-qdrant-cloud-retired)**
for the vector half (2026-10-26). "Postgres as system of record" still holds.
**Context:** Multi-user retrieval over bilingual N4 materials with heavy metadata
filtering (lesson, grammar point, owner, visibility, language).
**Decision:** Vectors + document-tracking payload in **Qdrant Cloud**; all relational/
transactional state (users, quotas, decks, cards, sessions, source registry, content
rows) in **Postgres**. Join key is `source_id`.
**Why not pgvector?** At multi-user scale with payload pre-filtering, Qdrant's HNSW +
payload indexes + int8 quantization give better recall/latency and operational headroom;
its free tier already covers the MVP corpus. Postgres stays authoritative.
**Consequences:** Two stores to keep consistent → ingestion writes both idempotently;
`source_id` is the contract. Reviews/voice are unaffected if Qdrant is down.

### ADR-002 — Accuracy-first Gemini tiering
**Status:** Accepted.
**Decision:** **Gemini 3 Flash** is the workhorse (RAG, drills, feedback, mnemonics);
**3 Pro** is reserved for hard contrastive grammar / nuanced correction; **3.1
Flash-Lite** for high-volume structured tasks (furigana validation, tagging);
`gemini-embedding-001` for embeddings; **Gemini Live native audio** for voice.
**Why:** Pay more where reliability matters; 3.x resolves tasks in fewer retries, so cost
per *successful* answer is competitive. All paths go through a provider interface so a
model can be swapped.
**Consequences:** A model-router maps task → model; see [`backend/08`](23-gemini-model-router-and-prompts.md).

### ADR-003 — One container image, two entrypoints
**Status:** Accepted.
**Decision:** `api` (Cloud Run service) and `ingest` (Cloud Run Job) share one image.
**Why:** Identical deps (parsers, embedders); avoids drift; simpler CI.
**Consequences:** Image carries NLP deps even for the API; acceptable size trade-off.

### ADR-004 — Voice is always proxied through the API
**Status:** Accepted.
**Decision:** The browser never holds a Gemini key or talks to Gemini Live directly. The
api terminates the client WebSocket and bridges to an upstream Live socket, metering
audio seconds server-side.
**Why:** Key safety + mandatory quota enforcement (the main cost defense).
**Consequences:** api must handle bidirectional streaming; +1 hop latency (kept low by the
Singapore region + streaming partials). Reused by the live translator (ADR-011). See
[`48`](48-realtime-tutor-websocket.md).

### ADR-005 — FSRS, server-authoritative, offline-optimistic
**Status:** Accepted.
**Decision:** FSRS (`py-fsrs` server, `ts-fsrs` client). The **server is authoritative**
on scheduling state; the client schedules optimistically offline and reconciles via a
sync endpoint (last-write-wins keyed by `reviewed_at`, server recomputes state).
**Why:** Offline reviews must not lose data; FSRS beats SM-2 (~20–30% fewer reviews).
**Consequences:** Need a deterministic merge; see [`backend/09`](24-srs-fsrs-service.md).

### ADR-006 — JSON-over-the-wire is `snake_case`; UUIDv7 keys
**Status:** Accepted.
**Decision:** DB columns and all API JSON use `snake_case`; primary keys are UUIDv7
(time-sortable). TS view-models may use `camelCase`, mapped at the client edge.
**Why:** One serialization convention end-to-end; UUIDv7 gives sortable, index-friendly,
non-enumerable IDs without a central sequence.
**Consequences:** A single `caseMapper` at the api-client boundary; documented in
[`frontend/03`](../../frontend/docs/05-api-client-and-types.md).

### ADR-007 — Supabase Auth (Google provider) as the default identity path
**Status:** Proposed (verify in [`05`](12-security-and-quota.md)).
**Decision:** Use Supabase (Postgres + Auth Google provider + Storage + pooler) to
minimize auth glue; allowlist + roles + quotas live in our own tables. Fallback: Neon +
Auth.js if we want scale-to-zero DB.
**Why:** Least code for OAuth; integrated pooler and storage.
**Consequences:** Couples auth to Supabase; abstracted behind our `AuthService` so a
swap to Auth.js is contained.

### ADR-008 — Furigana is regenerated deterministically, never trusted from PDFs
**Status:** Accepted.
**Decision:** Strip scraped ruby (which garbles, e.g. `変へん`); regenerate readings from
morphology (fugashi/Sudachi) + JmdictFurigana, validated by Flash-Lite on ambiguity.
**Why:** Bilingual PDFs corrupt ruby; correctness is non-negotiable for a reading tool.
**Consequences:** The furigana stage runs **after** the parser-agnostic normalize step
(ADR-013) on plain text, so it's independent of which parser produced the layout; see
[`19-ingestion-parse-furigana.md`](19-ingestion-parse-furigana.md).

### ADR-009 — Single vector store, multi-tenant by payload filter
**Status:** Accepted; **amended by ADR-018** (2026-10-26). It was one Qdrant collection
(`nihonjung_materials`); now it is one Postgres table `chunks`. The tenancy rule is unchanged.
**Decision:** One shared store; isolate tenants via the `owner_id` + `visibility` filter,
not per-user collections/tables.
**Why:** Testers mostly share the owner's corpus (`visibility=shared`); per-user
collections would explode ops with no benefit.
**Consequences:** Every search **and scroll** MUST include the visibility/owner filter
(`visibility = 'shared' OR owner_id = :me`); `VectorRepo` builds it, callers cannot opt out.
See [`09-vector-store-pgvector.md`](09-vector-store-pgvector.md).

### ADR-010 — Feature-sliced frontend, contract-typed
**Status:** Accepted.
**Decision:** Organize the PWA by feature slice (`features/speaking`, `features/kanji`…)
with shared `entities/` and `shared/`; types are generated/derived from the API contract.
**Why:** Each MVP feature is independently shippable and testable.
**Consequences:** See [`frontend/01`](../../frontend/docs/02-project-structure.md).

### ADR-011 — Live Speech Translator reuses the voice proxy, but is ungrounded
**Status:** Accepted.
**Context:** A new feature (F14): a real-time two-way **interpreter** for talking to staff
/ 日本人 — speak ID/EN, see/hear Japanese, and vice-versa, with live captions.
**Decision:** Implement the translator on the **same WebSocket proxy + quota metering** as
voice (ADR-004), but with a **translation config/persona** instead of a tutor persona, and
**no RAG/corpus filter** — it must faithfully interpret arbitrary real-world speech, not
restrict to N4 materials. Direction is swappable mid-session.
**Why:** Maximal reuse of the streaming + key-safety + metering machinery; teaching-grounding
would actively harm interpretation fidelity.
**Consequences:** A second WS route `/translator/session` with its own message schema;
`session_mode='translator'`; sessions can be ephemeral (privacy) or saved. See
[`backend/13`](17-translator-websocket.md) and
[`frontend/11`](../../frontend/docs/13-feature-translator.md).

### ADR-012 — GCP runtime region is `asia-southeast1` (Singapore)
**Status:** Accepted.
**Context:** The owner relocates to Tokyo in September, which tempted a Tokyo
(`asia-northeast1`) region. But physical user location ≠ best deploy region for a small,
CDN-fronted PWA.
**Decision:** Pin **all GCP runtime (Cloud Run service + ingest job + Secret Manager + GCS)
to `asia-southeast1` (Singapore)**. Static assets stay on a global CDN; Postgres/Qdrant are
managed regionally (Qdrant cluster already in SEA/`australia-southeast1`).
**Why:** Singapore is a stable, central SEA/JP hub with full Cloud Run + Gemini
availability and proximity to current data + testers; CDN makes client latency
region-independent; avoids a migration if plans change.
**Consequences:** Region constants and deploy commands use `asia-southeast1` everywhere
(see [`06`](26-environment-and-config.md), [`07`](28-deployment-cloudbuild-cloudrun.md)). Revisit only if
Live audio latency from Japan proves unacceptable in testing (deep-research item).

### ADR-013 — Parser-agnostic ingestion via a normalized intermediate representation (IR)
**Status:** Accepted.
**Context:** The corpus is parsed today by **LlamaParse** (agentic layout parser — rich
`pages[].items[]` with type/level/bbox/table html·csv). We must be able to **swap parsers**
later (Gemini multimodal, Docling, a better agentic parser) without rewriting ingestion.
**Decision:** Ingestion does **not** depend on any parser's output shape. Each parser is a
`ParserProvider` adapter that maps its native result into one **normalized IR**
(`ParsedDocument` of ordered `Block`s with type, text, md, level, bbox, table data,
`section_path`). Everything downstream (normalize → furigana → enrich → chunk → embed →
upsert) consumes only the IR.
**Why:** Decouples the volatile parser from the stable pipeline → cheap to scale/swap
parsers; LlamaParse is "best effort, non-deterministic" and we treat its result as input,
not contract.
**Consequences:** A thin `LlamaParseProvider` now; the IR is the real interface. See
[`18-ingestion-overview-and-job.md`](18-ingestion-overview-and-job.md),
[`19-ingestion-parse-furigana.md`](19-ingestion-parse-furigana.md),
[`25-providers-and-integrations.md`](25-providers-and-integrations.md).

### ADR-014 — Chunks are self-contained and **mergeable** (vector store as content store)
**Status:** Accepted. Written for Qdrant points; since **ADR-018** the same payload lives in
`chunks.payload` (jsonb) and every rule below applies unchanged.
**Context:** We want retrieval to return precise chunks **and** be able to reconstruct
larger coherent passages/sections/whole documents from the vector store — because each
chunk already carries full text + structure + metadata.
**Decision:** Every Qdrant point is **self-contained**: payload holds the full chunk `md`
(incl. tables as md/html/csv), the `section_path` (heading hierarchy), `chunk_index`,
`prev_chunk_id`/`next_chunk_id` (doc-order linked list), `block_ids`, page + bbox, and all
doc-tracking fields. This lets us **merge back** neighbors or a whole `section_path`/
`source_id` by ordered concatenation — no re-fetch from the source file.
**Why:** Better answers (expand a hit to its full section), and the store becomes the
durable, queryable representation of the corpus, resilient to losing the original parse.
**Consequences:** Larger payloads (fine — Qdrant payload on disk); the chunker emits the
linked-list + section metadata; the retrieval service offers neighbor/section expansion.
See [`09-vector-store-pgvector.md`](09-vector-store-pgvector.md),
[`20-ingestion-chunk-embed-upsert.md`](20-ingestion-chunk-embed-upsert.md),
[`22-rag-retrieval-service.md`](22-rag-retrieval-service.md).

### ADR-015 — All LLM access goes through LangChain / LangGraph (typed, structured)
**Status:** Accepted.
**Context:** Calling the Gemini REST API by hand returns untyped JSON that must be parsed
defensively, and our agentic features (tutor, drills, structured extraction) need tool/agent
orchestration.
**Decision:** Every **text/generation** call goes through a single `app/llm.py` `LLMProvider`
built on **LangChain `ChatGoogleGenerativeAI`**; prefer `LLMProvider.structured(Schema)` for
**type-safe Pydantic output** (`with_structured_output`). Multi-step/agent flows are built as
**LangGraph** graphs that consume these models. **Embeddings** use the typed `google-genai`
SDK (`Embeddings.embed_documents/embed_query`). **No raw `httpx`/curl to Gemini for
generation.** The provider is model-agnostic (`GEMINI_MODEL` env; OpenAI swap is a one-liner).
**Why:** Type safety, reliable structured output, and a standard agent runtime; avoids brittle
hand-parsing.
**Consequences:** Deps add `langchain-core`, `langchain-google-genai`, `langgraph`,
`google-genai`. The earlier raw-REST embedding/router design is superseded. See
[`23-gemini-model-router-and-prompts.md`](23-gemini-model-router-and-prompts.md) and
[`25-providers-and-integrations.md`](25-providers-and-integrations.md).

### ADR-016 — Per-language records via LLM translation at ingest (not single embedding space)
**Status:** Accepted (supersedes the "one multilingual embedding space" note in
[`04-data-architecture.md`](04-data-architecture.md) §4).
**Context:** Materials are authored in one language (e.g. **id**) with Japanese examples. A UI
that lets the user pick **id** or **en** must return results in that language; relying purely
on cross-lingual embedding retrieval gave weak/empty matches in practice.
**Decision:** The materials **owner declares** the `source_lang` and an optional
`translate_to: ["en", …]` at ingest. After parse→IR→chunk (source lang), we **LLM-translate
each chunk** (preserving Japanese; translating only the prose/glosses) and store a **separate
Qdrant record per language**, each tagged `lang`. Retrieval filters by the UI `lang`.
Translation is **per-chunk** (bounded concurrency) — never a whole document in one invoke
(context limit). Point ids are content + language scoped.
**Why:** Reliable same-language retrieval + display; keeps Japanese intact; owner controls
which languages exist.
**Consequences:** ~N× records + translation cost per added language (opt-in via `translate_to`).
See [`19-ingestion-parse-furigana.md`](19-ingestion-parse-furigana.md),
[`20-ingestion-chunk-embed-upsert.md`](20-ingestion-chunk-embed-upsert.md) and `jobs/pipeline/translate.py`.

### ADR-017 — Source files in GCS; one Secret Manager secret = the entire env
**Status:** Accepted.
**Decision (storage):** On ingest we store the **artifact** (the sliced PDF for a page range,
or the file as-is) in GCS (`gs://nihonjung-materials/sources/<cache_key>`) and keep
`sources.gcs_path`. Upload is best-effort in dev (ADC); skipped with a warning if creds absent.
**Decision (secrets):** **One** Secret Manager secret (**`nihonjung-env`**) holds the *whole*
`.env`, not one secret per variable. Cloud Run mounts it as a file and the app loads it via
`ENV_FILE` (`app/core/config.py`); locally `ENV_FILE` defaults to `backend/.env`. Push with
`make secret-push`.
**Why:** Simple, one artifact to manage/rotate; mirrors local `.env` exactly → easy deploys.
**Consequences:** Deploy mounts a single secret + sets `ENV_FILE`; see
[`28-deployment-cloudbuild-cloudrun.md`](28-deployment-cloudbuild-cloudrun.md).

### ADR-018 — Vectors live in Postgres (pgvector); Qdrant Cloud retired
**Status:** Accepted (2026-10-26). Supersedes the vector half of ADR-001; amends ADR-009.
**Context:** The Qdrant Cloud **free** cluster was deleted for inactivity. Qdrant suspends free
clusters after 1 week unused and deletes them after 4. It held the only copy of the vectors.
Postgres, GCS and the parser cache (`raw_parses`) survived. The corpus is personal-scale
(~1–5k chunks × 1536d ≈ tens of MB). The workload is ingest upserts, filtered top-k search and
ordered scrolls. Nothing here needs a dedicated vector engine.
**Decision:**
- Chunks live in one Postgres table **`chunks`**, using **pgvector** (`vector(1536)`, cosine).
- `payload jsonb` holds the full `ChunkPayload`, so ADR-013/014 are unchanged.
- Filter columns (`owner_id`, `visibility`, `lesson`, `lang`, `page`, `chunk_index`,
  `content_type`) are **generated** from the payload. A payload patch therefore can never drift
  from its filters.
- `source_id` is a real FK → `sources(id) ON DELETE CASCADE`.
- **Exact KNN, no ANN index.** At this scale a sequential distance scan takes milliseconds, and
  it always fills top-k under any filter. pgvector's HNSW filters *after* the index scan and can
  under-fill. Add HNSW + `hnsw.iterative_scan` only when `chunks` passes ~50k rows.
- **The vectors are derived data.** `scripts/rebuild_vectors.py` rebuilds them from
  `raw_parses` with **zero parser calls**. Losing the index means a rebuild, not data loss.

**Why not self-host Qdrant/Weaviate on a VM?** About $15–20/mo plus patching, snapshots and
firewalling, for a corpus that fits in one table. GCP's free VM is US-only, which conflicts with
ADR-012. Qdrant is open source too, so Weaviate would only add a rewrite.
**Why not Firestore vector search?** It is a second database with no transactions or joins with
Postgres, and each filter combination needs its own composite vector index.
**Why not Vertex AI Vector Search?** It bills an always-on index endpoint.
**Consequences:**
- There is one store to back up (Postgres) and no cross-store consistency. Deleting a source
  cascades to its vectors.
- Local and prod no longer share vectors; each env owns its `chunks`. The sync scripts copy them,
  or an env rebuilds from its own cache (doc 43).
- Chunk ids stay deterministic **UUIDv5** (`chunk_point_id`). This is a deliberate exception to
  ADR-006 (UUIDv7): content-stable ids keep re-ingest idempotent and keep
  `exercises.evidence_chunk_ids` valid across a rebuild.
- The `CREATE EXTENSION vector` migration uses `op.execute`, because Alembic has no builder for
  extensions. It is the one sanctioned exception to "`op.*` builders only".
- `qdrant-client` and the `QDRANT_*` env are removed. `VECTOR_DIM` (default 1536) must match the
  column type.
See [`09-vector-store-pgvector.md`](09-vector-store-pgvector.md).

### ADR-019 — Voice (STT/TTS) moves from ElevenLabs to Google Cloud Speech
**Status:** Accepted (2026-10-31). Amends ADR-004 (the proxy stays; the upstream changes).
**Context:** Every spoken clip (kanji readings, lesson sentences, translator output, tutor
clauses) and every transcription (kanji recall, translator turns, tutor turns) went through
ElevenLabs (`scribe_v2` / `scribe_v2_realtime` STT, `eleven_multilingual_v2` TTS with the
"Frieren" voice). ElevenLabs is a **monthly subscription** on top of the stack; the GCP project
`nihonjung` already has settled credit billing, and both Speech-to-Text v2 and Text-to-Speech
(Chirp 3 HD) are pay-per-use there. The ElevenLabs API key was also the one voice secret the
service-account auth could not cover.
**Decision:**
- **TTS:** Google Cloud Text-to-Speech, **Chirp 3 HD** voices, MP3 out —
  `app/providers/google_tts.py` (`GoogleTts`, ledger model label `chirp3-hd`). One voice per
  language (`GOOGLE_TTS_VOICE_JA/EN/ID`, default `*-Chirp3-HD-Kore`); `synthesize(text, *,
  language="ja", gcs_key=None, use_cache=True)`. The GCS clip cache keeps the content-hash
  layout (`tts/{YYYY_MM_DD}/{sha256}.mp3`), namespaced `google` so no old clip is served. The
  pace curve (1.2 / 1.15 / 1.08 / 1.0 by text length) maps onto `speaking_rate`. The
  `previous_text` / `stability` knobs are gone — Chirp 3 HD has none.
- **STT:** Google Cloud Speech-to-Text **v2**, model **`chirp_2`**, location
  **`asia-southeast1`** — `app/providers/google_stt.py` (`GoogleStt` one-shot via `recognize`
  with auto-decoding; `GoogleSttRealtime` / `RealtimeSttSession` streaming). Keyterms become
  STT v2 **model adaptation** (inline `PhraseSet`, boost 10, hiragana + katakana variants,
  max 40 phrases).
- **Auth:** no API key. `app/providers/gcp_auth.py::load_gcp_credentials()` is shared by GCS
  and both speech clients: the service account in `GCS_CREDENTIALS_PATH` locally, ADC /
  Workload Identity (`nihonjung-run`) on Cloud Run. Both SAs need `roles/speech.client`;
  TTS needs no extra role. `ELEVENLABS_API_KEY` is removed from `nihonjung-env`.
- **Kill switch:** `GOOGLE_SPEECH_ENABLED=false` → every voice route answers 503.
- **Metering:** `usage_events.provider = 'google'` for `tts` / `stt` rows. Prices in
  `quota_service.py`: TTS **$30 per 1M chars** ($0.03/1K; Google's first 1M chars/month are
  free), STT **$0.016 per minute** (≈ $0.000267/s), billed on audio streamed.
- The WebSocket event protocol (`partial` / `final` / `error`, `audio_base64` PCM16 16 kHz,
  4096-byte frames) is **unchanged**. `partial` is now rare (see below).

**Measured (2026-10-31), which shaped the implementation:**
- **Why not `chirp_3`:** it returns **403 "no longer generally available"** for `ja-JP` in
  `asia-southeast1` *and* `asia-northeast1`; it is GA only in the `us` / `eu` multi-regions.
  **Why `asia-southeast1`:** `chirp_2` there transcribes ja / en / id correctly, which keeps
  ADR-012 (one region, no trans-Pacific hop on the realtime path).
- **Chirp streaming sends no interim results.** Per utterance it emits
  `SPEECH_ACTIVITY_BEGIN`, then `SPEECH_ACTIVITY_END` ≈ 0.7 s after the speaker stops, then
  **one** `is_final` ≈ 0.5 s later. Its voice-activity *timeouts* close the stream, and a stream
  lives at most 5 min. None of that maps onto "a turn ends after N s of silence", so
  **turn-taking is ours:** **one short Google stream per utterance**. The silence gate
  (`stt_vad_silence_secs` 1.1 s / `translator_vad_silence_secs` 2.5 s / the tutor's level-adaptive
  window) is measured from the **speech-end offset Google reports** (audio time, so Google's
  detection lag is absorbed, not added); a new `BEGIN` cancels it; commit = half-close → Google
  flushes → ONE `final`; the next audio frame opens a fresh stream. Nothing is billed between
  turns, and the tutor's old STT keepalive (silence trickle every 8 s) is **removed** — there is
  no idle socket any more.
- **Hallucination guard:** on pure silence `chirp_2` returned confident garbage
  ("はい。はい。", "333-22-22-22") with **no** activity events. A stream that never saw
  `SPEECH_ACTIVITY_BEGIN` therefore yields a **blank** `final`, never text.

**Why not Gemini Live / a hosted agent?** Unchanged from doc 47: the agent is ours
(LangGraph, ADR-015); the voice layer is a dumb STT/TTS pair behind the proxy (ADR-004).
**Consequences:**
- `elevenlabs_stt.py`, `elevenlabs_tts.py`, every `elevenlabs_*` setting / `ELEVENLABS_*` env
  var and the `elevenlabs` package are gone; `google-cloud-speech` +
  `google-cloud-texttospeech` are added. APIs `speech.googleapis.com` +
  `texttospeech.googleapis.com` are enabled on `nihonjung`.
- "Learner stops → STT `final`" is now ≈ the gate value, **min ≈ 2 s** even at a 0 s gate
  (Google's own endpointing: ≈ 0.7 s to `END` + ≈ 0.5 s to `is_final` + flush). The UI must not
  rely on live partial captions; the `final` is the caption.
- One consistent voice per language across kanji, lessons, translator and tutor; the translator
  speaks EN / ID output in the matching `en` / `id` voice.
- TTS is an async grpc client (`TextToSpeechAsyncClient`), so the "TTS must never block the
  event loop" wrapper from doc 48 is no longer needed.
See [`25-providers-and-integrations.md`](25-providers-and-integrations.md),
[`31-kanji-rich-review.md`](31-kanji-rich-review.md) §6,
[`34-voice-translator-pipeline.md`](34-voice-translator-pipeline.md),
[`48-realtime-tutor-websocket.md`](48-realtime-tutor-websocket.md).

---

## 3. Decision index → affected docs

| ADR | Primary docs |
|-----|--------------|
| 001 Qdrant/PG split (superseded by 018) | [`03`](04-data-architecture.md), [`backend/02`](05-database-schema.md) |
| 002 Gemini tiering | [`backend/08`](23-gemini-model-router-and-prompts.md), `/04-resources.md` |
| 003 One image | [`backend/01`](03-project-structure.md), [`07`](28-deployment-cloudbuild-cloudrun.md) |
| 004 Voice proxy | [`48`](48-realtime-tutor-websocket.md), [`12`](12-security-and-quota.md) |
| 005 FSRS sync | [`backend/09`](24-srs-fsrs-service.md), [`frontend/04`](../../frontend/docs/10-offline-sync-indexeddb.md) |
| 006 snake_case/UUIDv7 | [`04`](10-api-contract.md), [`backend/02`](05-database-schema.md) |
| 007 Supabase Auth | [`05`](12-security-and-quota.md) |
| 008 Furigana | [`backend/07`](18-ingestion-overview-and-job.md) |
| 009 Single store, tenant filter | [`09`](09-vector-store-pgvector.md) |
| 010 Feature slices | [`frontend/01`](../../frontend/docs/02-project-structure.md) |
| 011 Live translator | [`backend/13`](17-translator-websocket.md), [`frontend/11`](../../frontend/docs/13-feature-translator.md) |
| 012 Singapore region | [`06`](26-environment-and-config.md), [`07`](28-deployment-cloudbuild-cloudrun.md) |
| 013 Parser-agnostic IR | [`18`](18-ingestion-overview-and-job.md), [`19`](19-ingestion-parse-furigana.md), [`25`](25-providers-and-integrations.md) |
| 014 Mergeable chunks | [`09`](09-vector-store-pgvector.md), [`20`](20-ingestion-chunk-embed-upsert.md), [`22`](22-rag-retrieval-service.md) |
| 015 LangChain/LangGraph LLM | [`23`](23-gemini-model-router-and-prompts.md), [`25`](25-providers-and-integrations.md) |
| 016 Per-language records (translate at ingest) | [`19`](19-ingestion-parse-furigana.md), [`20`](20-ingestion-chunk-embed-upsert.md), [`04`](04-data-architecture.md) |
| 017 GCS source files + one env secret | [`28`](28-deployment-cloudbuild-cloudrun.md), [`26`](26-environment-and-config.md) |
| 018 pgvector in Postgres (Qdrant retired) | [`09`](09-vector-store-pgvector.md), [`05`](05-database-schema.md), [`20`](20-ingestion-chunk-embed-upsert.md), [`43`](43-source-promote-local-to-prod.md) |
| 019 Google Cloud Speech (ElevenLabs retired) | [`25`](25-providers-and-integrations.md), [`31`](31-kanji-rich-review.md), [`34`](34-voice-translator-pipeline.md), [`48`](48-realtime-tutor-websocket.md), [`26`](26-environment-and-config.md), [`29`](29-observability-and-cost.md) |

> Next: [`03-data-architecture.md`](04-data-architecture.md).

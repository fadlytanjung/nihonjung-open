# backend/CLAUDE.md — NihonJung API + ingestion

FastAPI (Python 3.12) on Cloud Run, **one image / two entrypoints** (api service + ingest
Job, ADR-003). Implement from [`backend/docs/`](docs/00-overview.md). Read the root
[`/CLAUDE.md`](../CLAUDE.md) first.

## Stack
FastAPI · Pydantic v2 · SQLAlchemy 2.0 async + `asyncpg` · Alembic · `pgvector` ·
`google-genai` · `py-fsrs` · `fugashi`/`unidic-lite` · LlamaParse. Lint/type/test: `ruff` ·
`mypy` (strict on `services/`+`repositories/`) · `pytest` + `testcontainers`.

## Project structure — follow `docs/03-project-structure.md` (do NOT dump files in `app/` root)
Files live in their layer; never add flat modules like `app/pipeline.py`/`app/services.py` at
the root. Current layout:
```
app/core/        config, logging          app/schemas/     Pydantic DTOs (ir, vector, ingest, retrieve)
app/db/          engine, session, base    app/repositories/ DB access incl. pgvector (source_repo, vector_repo)
app/models/      SQLAlchemy ORM (1/domain) app/services/    orchestration (ingestion_service, retrieval_service)
app/providers/   external adapters        app/jobs/pipeline/ parse/chunk/pdf stages
app/routers/     thin HTTP handlers
```
Need shared helpers? add `app/utils/` (or `app/core/`), `app/shared/`, `app/tools/` — a new
**folder**, not loose root files. Deps point inward: `routers → services → repositories /
providers`; external SDKs reached **only** through `providers/`. Routers are thin
(validate → one service call → map result).

## Key subsystem docs
| Topic | Doc |
|-------|-----|
| Architecture/runtime, flows | `01-architecture-and-runtime.md` |
| **DB schema (DDL)** | `05-database-schema.md` · ORM `06` · DTOs `07` · repos `08` |
| **Vector store** (pgvector `chunks`, mergeable payload) | `09-vector-store-pgvector.md` |
| **API contract** (shared) | `10-api-contract.md` |
| Auth / security / quota | `11-auth-service.md`, `12-security-and-quota.md` |
| REST handlers | `14` srs/kanji · `15` library/admin/dashboard |
| Translator WS (F14) | `17-translator-websocket.md` (contract) + `34-voice-translator-pipeline.md` (internals) |
| **AI Tutor (F1) — next** | `47-realtime-tutor-agent.md` (agent) · `48-realtime-tutor-websocket.md` (realtime pipeline) |
| Notifications · kanji delivery · enrichment | `35` · `36` · `37` |
| Ingestion | `18` overview/IR · `19` parse+furigana · `20` chunk/embed/upsert · `21` refdata · **`43`** local→prod copy |
| RAG · model router · FSRS · **kanji rich review** | `22` · `23` · `24` · **`31`** |
| **Lessons (exercise bank)** | **`38`** model · **`39`** generation (one-button AI, §0) · **`40`** merge-back · **`41`** review/improve · **`42`** delivery (supersedes the retired drills spec) |
| **Admin / ingestion / plans** | `15` library+admin CRUD+usage SQL · `18` §7 upload-once+slice · **`44`** plans/entitlements (deferred); RBAC+XSS in `12` §4b |
| Env · container · deploy · obs · test | `26` · `27` · `28` · `29` · `30` |

## Non-negotiable rules
- **snake_case wire, UUIDv7 PKs** (ADR-006). DB enums owned by migrations (`create_type=False`).
- **Quota:** middleware pre-check + post-write; atomic `usage_daily` upserts; voice meters
  audio mid-stream and stops gracefully (`12-security-and-quota.md`).
- **Visibility filter is mandatory** on every vector search/scroll (`09`, ADR-009) — enforced in
  `VectorRepo`, never optional.
- **The vector schema is OURS — never copy a parser's payload into the vector store** (ADR-013). Flow is
  always: parser native JSON → **our IR** (`schemas/ir.py`, mapped in the parser adapter) →
  **our `ChunkPayload`** (`schemas/vector.py`, built by `jobs/pipeline/chunk.py`) → `chunks`.
  Adding/swapping a parser = a new `ParserProvider` adapter only; the IR, chunker, and `chunks`
  schema do not change. Do **not** reshape the vector store to match LlamaParse.
- **Chunks are mergeable** (ADR-014): payload carries full `md` + order + `section_path`
  + prev/next links so passages reconstruct from the store; RAG expands hits to section windows.
- **Vectors live in Postgres** (pgvector `chunks`, ADR-018) and are **derived data**: rebuild from
  the parser cache with `make rebuild-vectors` (re-embeds only — never calls LlamaParse/LandingAI).
  Exact KNN, no ANN index until ~50k chunks (doc 09 §7). Chunk ids are content-stable uuid5.
- **Furigana regenerated deterministically** (ADR-008), never trusted from PDFs.
- **Content tables fill by source, not by scraping** (doc 21). `kana` = deterministic seed
  (`scripts/seed_kana.py`). `kanji` fills **by source type**: a **PDF/lesson** runs the Unicode
  scan (`app/utils/japanese.py`) → `record_kanji` → `kanji`+`kanji_sources` (corpus coverage). An
  **image card** does **NOT** scan (its OCR is full of incidental label/compound glyphs that swamp
  the table) — instead a multimodal Gemini pass (`jobs/pipeline/kanji_card.py` →
  `ContentRepo.upsert_kanji_from_card`, inside `run_ingestion`, same `/ingest/upload`, no special
  mode) records only the **headword** kanji and fills readings/`meaning_id`/`meaning_en`/mnemonic
  + `vocab` compounds. Remaining facts
  (`strokes`/`radicals`/`jlpt`/`pitch`) come from KANJIDIC2/JMdict (the open data **behind**
  jisho — never scrape jisho.org). Scope kanji by what appears in our N5/N4 materials, **not** by
  KANJIDIC2's `jlpt` field (it's the old 4-level; no official N5/N4 list). **Card extraction
  MERGES** (unions readings, fills empty scalars only, never overwrites a `mnemonic_edited`
  mnemonic) so a glyph first seen in a PDF is enriched when its card lands later; the LLM only
  transcribes what's on the card (no invented readings) + writes material glosses/mnemonics.
- **Secrets** only via Secret Manager; never log tokens/audio/full prompts/raw emails.
- **Region `asia-southeast1`**; resources named `nihonjung*` (`28` §2). Postgres pooler
  (transaction mode) is mandatory; `statement_cache_size=0` for PgBouncer.

## Migrations (Alembic) — conventions
- **One table per migration file** — never multiple `create_table` in one file. (Indexes for
  that table go in the same file.)
- **Use `op.*` builders** (`op.create_table`, `op.create_index`), **never raw SQL**
  (`op.execute("CREATE TABLE …")`). Sole exception: `CREATE EXTENSION` (no builder exists) in its
  own migration — e.g. `0059_vector_extension` (ADR-018).
- **Timestamp-named files** so `ls migrations/versions` sorts oldest→newest; `file_template` in
  `alembic.ini` enforces it. Create with `make revision m="short msg"`; keep slug short (≤24).
- Revision IDs short + ordered (`0001_raw_parses`, `0002_sources`, …); chain via `down_revision`.
- Apply with `make migrate`; reset the dev DB with `make db-reset`.

## LLM access — always via `app/providers/llm.py` (LangChain / LangGraph)
- **Never call the Gemini REST API by hand** (no raw `httpx`/curl for generation). For text
  output use `LLMProvider.structured(MySchema)` → **type-safe Pydantic** output; for free text
  use `LLMProvider.chat()`. These are LangChain `ChatGoogleGenerativeAI` models, which is what
  **LangGraph** nodes consume (ADR-015).
- **Embeddings** use the typed `google-genai` SDK via `Embeddings.embed_documents/embed_query`.
- Model is `GEMINI_MODEL` (chat) / `GEMINI_EMBED_MODEL` (embeddings) from env.

## Multilingual, storage, secrets (ADR-016/017)
- **Per-language records.** Materials have a `source_lang` (owner-declared) + optional
  `translate_to=["en",…]`. After chunking in the source lang, **LLM-translate each chunk**
  (`jobs/pipeline/translate.py`, per-chunk — never a whole doc in one invoke; preserve
  Japanese) and store a **separate `chunks` row per language** (tagged `lang`). Retrieval
  filters by the UI `lang`. Do NOT rely on cross-lingual embedding alone.
- **Store the artifact in GCS** on ingest (sliced PDF for a page range, else the file as-is) →
  `sources.gcs_path` (`providers/storage.py`, best-effort/ADC in dev). `make bucket` creates it.
- **One secret = the whole env.** A single Secret Manager secret `nihonjung-env` holds the
  entire `.env`; the app loads it via `ENV_FILE` (`make secret-push` to publish). Never create
  one secret per variable.

## Run it (local) — see `README.md`
```bash
cd backend
make install      # uv sync
make db-reset     # create local 'nihonjung' DB + run all migrations
make dev          # API on :8080 (reload)
make ingest       # ingest sample-module.pdf pages 3-15; make verify -> vector store counts
make rebuild-vectors  # re-embed chunks from the parser cache (no parser calls; ARGS=--dry-run)
```
CI gate before deploy: `ruff` + `mypy` + `pytest -m "not eval"` (`28` §8, `30`).

# backend/09 — Vector Store (pgvector `chunks` table)

> The vector store is a **Postgres table**. This doc covers its design, the generated filter
> columns, the `VectorRepo` wrapper, the **mandatory** ownership/visibility filter on every
> search and scroll (ADR-009), and how the index is rebuilt from the parser cache (ADR-018).
> It lives in the system-of-record database ([`05-database-schema.md`](05-database-schema.md)
> §4b) and joins `sources` by a real FK.
>
> **History:** until 2026-10 this was a Qdrant Cloud collection `nihonjung_materials`. The free
> cluster was deleted for inactivity, and ADR-018 moved vectors into Postgres. The payload
> contract (ADR-013/014) did not change. **Rollout 2026-10-26:**
> - Local: 1,166 chunks.
> - Prod (Supabase): 316 sources rebuilt into 3,218 chunks with zero parser calls; `sources` was
>   byte-identical before and after.
> - All 4,362 prod evidence refs resolve (960 re-pointed by `make repair-evidence`).

---

## 1. Table `chunks`

| Property | Value | Why |
|----------|-------|-----|
| Vector | `vector(1536)` (MRL dim of `gemini-embedding-001`, `VECTOR_DIM`) | Same dim as before, so no re-tuning |
| Distance | cosine (`<=>`), score = `1 - distance` | Same score scale Qdrant's cosine returned |
| Index | **none on `embedding`** (exact KNN) | At ~1–5k rows an exact scan takes ms and always fills top-k under filters. HNSW filters *after* the index scan and can under-fill. |
| Filter columns | `owner_id`, `visibility`, `lesson`, `lang`, `content_type`, `page`, `chunk_index`, **generated** from `payload` | A payload patch updates them automatically, so filters cannot drift |
| Key | `id` = deterministic UUIDv5 `chunk_point_id` (ADR-018 exception to UUIDv7) | Re-ingest overwrites in place; evidence links survive a rebuild |
| FK | `source_id → sources(id) ON DELETE CASCADE` | Deleting a source drops its vectors |

```sql
-- migration 0059_vector_extension (op.execute — no Alembic builder for extensions, ADR-018)
CREATE EXTENSION IF NOT EXISTS vector;

-- migration 0060_chunks
CREATE TABLE chunks (
    id            uuid PRIMARY KEY,                       -- chunk_point_id (uuid5), not uuid7
    source_id     uuid NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    embedding     vector(1536) NOT NULL,
    payload       jsonb NOT NULL,                         -- the full ChunkPayload (ADR-013/014)
    owner_id      text    GENERATED ALWAYS AS (payload->>'owner_id') STORED,
    visibility    text    GENERATED ALWAYS AS (payload->>'visibility') STORED,
    lang          text    GENERATED ALWAYS AS (payload->>'lang') STORED,
    content_type  text    GENERATED ALWAYS AS (payload->>'content_type') STORED,
    lesson        integer GENERATED ALWAYS AS ((payload->>'lesson')::integer) STORED,
    page          integer GENERATED ALWAYS AS ((payload->>'page')::integer) STORED,
    chunk_index   integer GENERATED ALWAYS AS ((payload->>'chunk_index')::integer) STORED,
    created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_chunks_source_id ON chunks (source_id, lang, page, chunk_index);  -- scroll + delete
CREATE INDEX ix_chunks_lesson    ON chunks (lesson, lang);                        -- chapter merge-back
```

Local Postgres needs the pgvector extension installed. Homebrew ships it for `postgresql@16`
(`brew install pgvector`). Supabase has it on every plan.

---

## 2. Chunk id & **mergeable** payload (ADR-014)

The row is **self-contained**: `payload` carries everything needed to filter, trace, ground and
**reconstruct** larger passages from the table alone, without re-reading the source file.

- **Id** = `chunk_point_id(key, lang, idx, text)` = `uuid5(CHUNK_NS, f"{key}:{lang}:{idx}:{text}")`
  where `key = source.cache_key or source.id` (`app/jobs/pipeline/chunk.py`). Re-chunking the
  same parse gives the same ids. Translated chunks hash the **translated** text, so a fresh LLM
  translation produces new ids.
- **Order + links:** `chunk_index`, `prev_chunk_id`/`next_chunk_id` and `section_path`.
- **Full content:** `md` (tables included), so merged output is coherent.
- The payload contract is `app/schemas/vector.py::ChunkPayload`, built by the chunker from the
  IR, never copied from a parser (ADR-013). Bump `PAYLOAD_SCHEMA_VERSION` when it changes.

---

## 3. The repo: upsert, the mandatory-filter search, scroll

`VectorRepo()` owns one lazily opened `AsyncSession` (`db.session.new_session()`). Reads share
it; every write commits immediately. Callers always `await vector.close()`. This keeps the
call-site contract the Qdrant client had: construct, use, close.

```python
# app/repositories/vector_repo.py
def _tenant(owner_id: str) -> ColumnElement[bool]:
    """ADR-009: shared material or the caller's own private material. Never optional."""
    return or_(Chunk.visibility == "shared", Chunk.owner_id == owner_id)

class VectorRepo:
    async def upsert(self, points: list[tuple[str, list[float], ChunkPayload]]) -> None:
        # INSERT … ON CONFLICT (id) DO UPDATE source_id/embedding/payload, in batches of 500
    async def delete_source(self, source_id: str) -> None:            # DELETE WHERE source_id
    async def search(self, vector, *, owner_id, top_k=8, lesson=None, lang=None) -> list[dict]:
        dist = Chunk.embedding.cosine_distance(vector)
        q = (select(Chunk.id, Chunk.payload, (1 - dist).label("score"))
             .where(_tenant(owner_id)).order_by(dist).limit(top_k))
        # + lesson (truthy only — 0/None means no filter) + lang
        # → [{"id", "score", "payload"}]
    async def scroll_chunks(self, *, owner_id, source_id=None, lesson=None, lang=None,
                            page_from=None, page_to=None) -> list[dict]:
        # _tenant + filters, ORDER BY source_id, lang, page, chunk_index → [{"id", "payload"}]
    async def set_source_payload(self, source_id: str, payload: dict) -> int:
        # UPDATE chunks SET payload = payload || :patch WHERE source_id → rows patched
    async def retrieve_by_ids(self, ids: list[str]) -> list[dict]:     # admin evidence review
    async def count(self) -> int: ...
    async def close(self) -> None: ...
```

- **`search()` and `scroll_chunks()` always inject `_tenant()`.** No code path reads chunks
  without it, except `retrieve_by_ids` (admin-only evidence review by exact id). The RAG service
  ([`22-rag-retrieval-service.md`](22-rag-retrieval-service.md)) cannot opt out.
- Return shapes match what the Qdrant wrapper returned (`id` as `str`, `payload` as `dict`), so
  the services ([`20`](20-ingestion-chunk-embed-upsert.md), [`22`](22-rag-retrieval-service.md),
  [`40`](40-content-merge-back-and-chapter-read.md), [`41`](41-content-review-and-improvement.md))
  did not change.
- The vector is bound through `pgvector.sqlalchemy.Vector`. It works over asyncpg with
  `statement_cache_size=0` (PgBouncer transaction pooler), with no custom codec registration.

---

## 4. Merge-back from the store (ADR-014)

`scroll_chunks` returns rows in document order (`source_id, lang, page, chunk_index`). Merge-back
([`40`](40-content-merge-back-and-chapter-read.md)) still sorts by its own key, so the order here
is a convenience, not a contract. The three granularities (neighbor window, section, whole
source) are ordered concatenations of `payload.md`.

---

## 5. Consistency with Postgres

- One database, so there is no cross-store drift. `sources.chunk_count` is set in the same
  ingest run that writes the chunks.
- **Re-ingest:** `delete_source(id)` then `upsert`. Identical content gives identical ids.
- **Shared ids across sources.** Two sources with the same `cache_key` and identical text map to
  the same id, and the last writer owns the row (`source_id` is updated on conflict). This is the
  same semantics Qdrant had. The rebuild replays sources in `created_at` order to reproduce it.
- **Down store** now means Postgres is down, and then everything is down. RAG callers still catch
  exceptions and degrade (tutor/translator hints are best-effort).

---

## 6. Rebuild from the parser cache (the vectors are derived data)

```bash
cd backend
uv run python -m scripts.rebuild_vectors --dry-run     # what would be rebuilt, no writes
uv run python -m scripts.rebuild_vectors               # ready sources whose chunk count is off
uv run python -m scripts.rebuild_vectors --all         # every ready source
uv run python -m scripts.rebuild_vectors --id <uuid>   # one source
```

`ingestion_service.reindex_source(id)` loads `sources.raw_parse_id → raw_parses.raw_json`, picks
the parser adapter whose `params_hash` matches the cached parse (LlamaParse or LandingAI, built
offline), then runs the same `to_ir → chunk → translate → embed → replace` path as ingestion.
- **Never calls a parser.** No cached parse means the source is reported and skipped.
- **Skips** the kanji-card multimodal pass and quota metering. That content already exists in
  Postgres.
- Sources are replayed in `created_at` order (see §5). The run is resumable: a source whose
  `chunks` count already equals `sources.chunk_count` is skipped unless `--all`.
- At the end it reports `exercises.evidence_chunk_ids` that no longer resolve. Only translated
  chunks can change ids (§2).
- **Then run `make repair-evidence`** (`scripts/repair_translated_evidence.py`). Evidence is
  resolved per page in both languages, so each dangling `en` ref is the translation of an `id` ref
  the exercise still cites (same source, page, `chunk_index`). The script swaps in those `en`
  counterparts, but only when the counts match exactly per exercise. Verified on the 2026-10 local
  rebuild: 161/161 refs across 90 exercises.

---

## 7. Scaling path

Exact KNN is fine to ~50k chunks. Past that, add
`CREATE INDEX … USING hnsw (embedding vector_cosine_ops)` and run filtered searches with
`SET LOCAL hnsw.iterative_scan = relaxed_order` (pgvector ≥ 0.8) so filters don't under-fill.
`halfvec(1536)` halves storage if the Supabase plan's disk gets tight.

> Next: [`11-auth-service.md`](11-auth-service.md) (REST + auth) or jump to ingestion
> ([`18`](18-ingestion-overview-and-job.md)).

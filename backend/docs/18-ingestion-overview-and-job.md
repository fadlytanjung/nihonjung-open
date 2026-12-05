# backend/18 — Ingestion Overview & Job

> The Cloud Run **Job** that turns a raw file into searchable, **mergeable** chunks (pgvector `chunks`, ADR-018) +
> structured Postgres rows. Built **parser-agnostic** around a normalized intermediate
> representation (IR) so the parser can be swapped without touching the pipeline (ADR-013),
> and produces self-contained chunks that can be merged back into sections/documents
> (ADR-014). Never runs in the request path.

---

## 1. Pipeline (parser-agnostic)

```mermaid
flowchart TD
    A[Raw file in GCS] --> P[ParserProvider.parse - LlamaParse today]
    P --> IR[Normalized IR - ParsedDocument of Blocks]
    IR --> N[Normalize text - strip broken ruby]
    N --> F[Furigana regen - fugashi + JmdictFurigana]
    F --> S[Section + structure - heading hierarchy]
    S --> C[Chunk - section-aware, mergeable]
    C --> EN[Enrich - kanji/vocab/grammar + EN gloss + refdata]
    EN --> EM[Embed - gemini-embedding-001]
    EM --> UQ[Upsert chunks to pgvector - full payload]
    EN --> UP[Upsert rows to Postgres - content tables]
    UQ --> R[sources.status = ready]
    UP --> R
    P -. parse fail .-> X[sources.status = failed - re-runnable]
```

**The parser is the only volatile box.** Everything from `Normalize` onward consumes the
**IR only** (§3) — so swapping LlamaParse for a future parser changes one adapter, nothing
downstream (ADR-013). Stages 19 (`parse + furigana`) and 20 (`chunk + embed + upsert`) detail
the code.

---

## 2. Job entrypoint

```python
# app/jobs/ingest.py  →  python -m app.jobs.ingest --source-id <uuid>
import argparse, asyncio, logging
from app.core.config import get_settings
from app.jobs.pipeline import run_pipeline

async def main(source_id: str) -> None:
    settings = get_settings()
    async with build_context(settings) as ctx:        # db pool, providers
        await run_pipeline(ctx, source_id=source_id)

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--source-id", required=True)
    args = ap.parse_args()
    logging.info("ingest start source_id=%s", args.source_id)
    asyncio.run(main(args.source_id))
```

Deployed as a Cloud Run Job (same image, overridden args; [`28-deployment-cloudbuild-cloudrun.md`](28-deployment-cloudbuild-cloudrun.md))
and triggered by `POST /library/uploads` ([`15-rest-library-admin-dashboard.md`](15-rest-library-admin-dashboard.md))
or manual `gcloud run jobs execute`.

---

## 3. The normalized IR (the real interface — ADR-013)

Every parser maps its native output into these types; the pipeline knows only these:

```python
# app/jobs/pipeline/ir.py
from pydantic import BaseModel, Field
from typing import Literal

BlockType = Literal["heading", "paragraph", "list", "table", "header", "footer", "image", "example"]

class BBox(BaseModel):
    page: int
    x: float; y: float; w: float; h: float
    confidence: float | None = None

class Block(BaseModel):
    id: str                         # stable within doc, e.g. "p1:7"
    order: int                      # global order across the document
    page: int
    type: BlockType
    text: str                       # plain text (normalized)
    md: str                         # rich markdown as the parser rendered it
    level: int | None = None        # heading level (1..6)
    ordered: bool | None = None     # list ordering
    table_html: str | None = None   # tables: structured forms preserved
    table_csv: str | None = None
    rows: list[list[str]] | None = None
    bbox: list[BBox] = []
    confidence: float | None = None
    lang: str | None = None         # detected per block (ja/id/en/mixed)
    section_path: list[str] = []    # ancestor heading titles (filled by the structure stage)
    meta: dict = Field(default_factory=dict)   # parser-specific extras (label, etc.)

class ParsedDocument(BaseModel):
    source_id: str
    file_hash: str
    parser: str                     # provider name (provenance)
    parser_version: str | None = None
    page_count: int
    page_sizes: dict[int, tuple[float, float]] = {}   # page → (w, h) for bbox scaling
    blocks: list[Block]
```

`Block.md` + `order` + `section_path` are what make chunks **mergeable** later (ADR-014):
the chunker carries them into the chunk payload so passages reconstruct from the store.

---

## 4. Orchestration & status machine

```python
# app/jobs/pipeline/__init__.py
async def run_pipeline(ctx, *, source_id: str) -> None:
    src = await ctx.sources.get(source_id)
    if src.status == "ready" and not ctx.force:
        return                                          # idempotent: already done
    await ctx.sources.set_status(source_id, "parsing")
    try:
        raw = await ctx.storage.download(src.gcs_path)            # GCS bytes
        doc = await ctx.parser.parse(raw, mime=src.mime_type, source=src)   # → IR  (stage 19)
        doc = normalize_and_furigana(doc)                          # stage 19
        doc = derive_sections(doc)                                 # heading hierarchy
        chunks = chunk_document(doc)                               # stage 20 (mergeable)
        content = extract_content(doc, chunks)                    # kanji/vocab/grammar/examples
        content = await enrich(ctx, content)                      # refdata + EN gloss
        vectors = await ctx.embeddings.embed_chunks(chunks)       # stage 20
        await upsert_all(ctx, src, chunks, vectors, content)      # chunks + content rows
        await ctx.sources.finalize(source_id, status="ready",
                                   chunk_count=len(chunks), pages=doc.page_count)
    except Exception as e:
        await ctx.sources.set_status(source_id, "failed", error=str(e))
        raise                                            # Job marks failed; re-runnable
```

| `sources.status` | Meaning |
|------------------|---------|
| `pending` | registered by upload, not yet processed |
| `parsing` | job in flight |
| `ready` | chunks + content rows written, `chunk_count` set |
| `failed` | error recorded; re-run the Job to retry (idempotent) |
| `superseded` | replaced by a newer `file_hash` of the same file |

---

## 5. Idempotency & re-ingest

- **Source dedupe:** `uq_sources_owner_filehash` — identical bytes never re-ingest.
- **Chunk dedupe:** point id = UUIDv5 of `source_id+chunk_index+normalized_text`
  ([`09`](09-vector-store-pgvector.md) §2) → re-running upserts the same points (no dupes).
- **Re-ingest a changed file** (new `file_hash`): register a new source, ingest it, then
  `delete_source(old)` on `chunks` + soft-supersede old PG rows (`superseded_by`). Crash-safe
  because every write is an idempotent upsert and `status` gates completion
  ([`04-data-architecture.md`](04-data-architecture.md) §6).
- **Write order:** replace the source's chunks (committed), then content rows, then
  `status=ready`; a crash leaves `parsing/failed` and replay converges. Lost vectors are
  rebuilt from `raw_parses` with no parser call (`reindex_source`, doc 09 §6).

---

## 6. Cost & scale

- Embeddings are the main spend — batched ([`20`](20-ingestion-chunk-embed-upsert.md) §3); LlamaParse
  has its own per-page cost (free tier for MVP).
- Job memory `2Gi`/cpu `2` ([`28`](28-deployment-cloudbuild-cloudrun.md)); morphology runs in a
  thread, never blocking.
- Parser-agnostic IR means scaling to a faster/cheaper parser later is one adapter swap.

## 7. Upload once → slice into chapters (the simpler authoring flow)

> **Status: design (SDD).** Today a 100-page file is re-uploaded/re-processed once per chapter with
> different page params — tedious and wasteful. New flow: **upload the file once**, then declare
> **slices** (page ranges + per-slice metadata) in dynamic fields; the backend slices the *already-
> stored* file and ingests **one source per slice** (each a chapter). Generation stays a separate,
> per-chapter button ([`39`](39-content-generation-pipeline.md)).

### 7.1 Staged upload + slice fan-out

```mermaid
flowchart TD
  U["POST /admin/uploads (file, once)"] --> S["original source (kind=original) + file in GCS, detect page_count"]
  S --> D["admin declares slices (dynamic rows): page_from/to + chapter_no + title + level + lang"]
  D --> P["POST /admin/uploads/:id/process (slices[])"]
  P --> SL["per slice: pdf_slice(pages) → GCS → child source (kind=material, parent_source_id, lesson=chapter_no)"]
  SL --> J["trigger ingest Job per source (the existing §4 pipeline)"]
  J --> R["each slice becomes a ready chapter source; Generate is clicked later, per chapter"]
```

- **`POST /admin/uploads`** (multipart, admin): stores the file **once in GCS** and inserts an
  `kind='original'` row in **`sources`** (no separate staging table, and **never raw bytes in
  Postgres** — see CLAUDE.md "Store the artifact in GCS"), detects `page_count` (PDF), returns
  `{ upload_id, file_name, page_count }`. No ingestion yet. Dedupe by `(owner_id, file_hash)` among
  originals (re-upload of the same bytes returns the existing original).
- **`POST /admin/uploads/{upload_id}/process`** (admin) body:
  ```jsonc
  { "slices": [
      { "page_from": 16, "page_to": 26, "chapter_no": 2, "title_id": "Bab 2 — Ini apa?",
        "level": "N5", "lang": "id", "visibility": "shared" },
      { "page_from": 27, "page_to": 37, "chapter_no": 3, "title_id": "Bab 3", "level": "N5" }
  ] }
  ```
  Downloads the original from GCS **once**, then for each slice: **physically slices the PDF** to its
  page range (`pdf_slice`, the same routine that already produces the "page_X_to_Y" artifacts),
  uploads the slice to GCS, creates a child `sources` row (`kind='material'`,
  `parent_source_id` → the original, `lesson=chapter_no`, `pages`, `title`, `visibility`, owner),
  links/creates the `chapters` registry row ([`38`](38-learning-content-model.md) §4.1), and
  **triggers the ingest Job** (§4) per source. Returns the created sources. One original → N chapter
  sources, each ingested independently and **idempotently** (§5) — re-processing a slice with the
  same range is a no-op. Because the original stays in GCS, re-slicing never needs a re-upload, and a
  failed slice can be re-processed (or its source re-ingested) without touching the others.

### 7.2 Reference upload (no chapter, no questions)
Some files are **reference only** — e.g. a kanji card image/PDF that should enrich `kanji`/`vocab`
but never become a lesson. Two ways, both fine:
- **Plain ingest, no slices:** call `process` with an empty `slices` (or `POST /admin/uploads/:id/process {"reference": true}`) → ingest the whole file as **one source with `lesson=NULL`**; it just runs the normal pipeline (incl. the multimodal kanji-card path) and is **never offered a Generate button** (generation is opt-in per chapter). No questions, no generation tokens.
- The legacy single-shot `POST /library/uploads` (§ [`15`](15-rest-library-admin-dashboard.md)) remains for this quick path.

> Net: **one upload → many chapters** (slices) **or** **one upload → one reference source** (no
> chapter). Generation is always a deliberate, separate per-chapter action.

### 7.3 No staging table — the original is just a `sources` row
There is **no `staged_uploads` table**. The once-uploaded file is a `sources` row with
`kind='original'` (`status='staged'`, `gcs_path` = the original in GCS, no page range, never
ingested). Each produced slice is a child `sources` row (`kind='material'`,
`parent_source_id` → the original) whose own `gcs_path` is its **sliced** artifact (so
merge-back/reader work per chapter). Two columns carry this on `sources`:
```sql
ALTER TABLE sources ADD COLUMN kind text NOT NULL DEFAULT 'material';  -- material | original
ALTER TABLE sources ADD COLUMN parent_source_id uuid REFERENCES sources(id) ON DELETE SET NULL;
-- one staged original per (owner, bytes); material/slice sources are unconstrained
CREATE UNIQUE INDEX uq_sources_owner_original ON sources (owner_id, file_hash) WHERE kind = 'original';
```
The admin sources list (`GET /admin/sources`) excludes `kind='original'` (they hold no chunks).
This reuses the existing `sources` + GCS + `raw_parses` cache, so a slice that fails after parse is
re-runnable without re-uploading — no new "staging" concept, no raw bytes in Postgres.

### 7.4 Promote local ingest rows to prod

Each env keeps its own vectors in Postgres (ADR-018). Re-ingesting on prod repeats LlamaParse +
embed spend. Instead, copy the **ingest slice — including the source's `chunks`**
with [`scripts/copy_source_to_prod.py`](../scripts/copy_source_to_prod.py). **Full runbook:**
[`43-source-promote-local-to-prod.md`](43-source-promote-local-to-prod.md).

| Copied | Not copied (do on prod) |
|--------|-------------------------|
| `raw_parses`, `sources` (+ parent `kind='original'`), **`chunks`**, `kanji`, `kanji_sources`, `vocab` | `chapters`, `exercises`, `generation_runs`, revisions, lesson progress, … |
| | Content generation / publish / improve |

```bash
uv run python scripts/copy_source_to_prod.py --audit
uv run python scripts/copy_source_to_prod.py --family --source-id <original-uuid> --sync-metadata --yes
```

Use `--sync-metadata` when prod rows pre-date the parent-source migration (`parent_source_id` NULL).

---

## 8. Open questions / to verify
- Trigger mechanism for the Job from upload/process (Run Admin API vs Pub/Sub).
- Per-source vs per-batch job granularity for many slices (fan-out N jobs vs one batched job).
- PDF slicing lib (pikepdf/pypdf) + non-PDF (PPTX/image) handling for the slice flow.
- LlamaParse tier/cost + rate limits at corpus scale.

> Next: [`19-ingestion-parse-furigana.md`](19-ingestion-parse-furigana.md) →
> [`20-ingestion-chunk-embed-upsert.md`](20-ingestion-chunk-embed-upsert.md).

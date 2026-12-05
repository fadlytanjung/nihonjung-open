# NihonJung backend — dev quickstart (ingestion + retrieval)

Working vertical slice: **upload PDF/image → LlamaParse (dev file-cache + local page slicing)
→ chunk (md + text + bbox + type) → Gemini embeddings → pgvector `chunks` table**, plus vector **retrieval**
with metadata. Ingestion is **non-blocking** (asyncio task; other requests are unaffected).
All LLM access goes through `app/llm.py` (LangChain chat/structured output + typed
`google-genai` embeddings — never raw curl).

## Prereqs
Python 3.12, `uv`, PostgreSQL 16 (`psql`/`createdb`) **with pgvector** (`brew install pgvector`),
and a filled `.env` (DATABASE_URL, LlamaParse `llx-…`, Gemini). `.env` is gitignored. Vectors live
in Postgres (ADR-018) — there is no separate vector DB to provision.

## Setup & run (Makefile)
```bash
cd backend
make install     # uv sync
make db-reset     # create local 'nihonjung' DB + run all migrations + seed kana
make dev          # API on http://127.0.0.1:8080 (reload)
```

## Ingest a real document + validate
```bash
make ingest                                   # MODUL SHOKYUU 1 FULL.pdf pages 3–15 (default)
make ingest ARGS='"/path/file.pdf" --page-start 1 --page-end 5'
make ingest-kanji                             # CETTA kanji cards (~/Documents/Japanese/Kanji/**)
make ingest-kanji ARGS='--limit 3'            # try a few first; add --dry-run to just list
make verify                                   # chunk counts + rebuild plan (dry run)
make rebuild-vectors                          # re-embed from the parser cache (no parser calls)
```

## Endpoints
| Method | Path | Notes |
|--------|------|-------|
| POST | `/api/v1/ingest/upload` | multipart `file` + optional `page_start`,`page_end`,`lesson`,`source_lang` (default `id`),`translate_to` (comma-sep, e.g. `en`). PDF or image; page range = PDF only. Returns `202 {source_id}`; ingests in the background. |
| GET | `/api/v1/ingest/sources` / `/sources/{id}` | status, `chunk_count`, `cache_hit` |
| POST | `/api/v1/retrieve` | `{query, limit, lesson?, lang?}` → hits with `text`, `md`, `lang`, `page`, `section_path`, `bbox`, … (`lang` filters to the UI language; omit/`0` lesson = no lesson filter) |

## Multilingual + storage + secrets
- **Per-language records (ADR-016):** with `translate_to=en`, each chunk is LLM-translated
  (Japanese preserved) and stored as a **separate `lang=en` record** alongside the `id` one;
  `/retrieve?lang=en` returns English. Translation is per-chunk (context-safe).
- **Source files in GCS (ADR-017):** the sliced/full artifact is stored at
  `gs://nihonjung-materials/sources/<cache_key>`; `make bucket` creates the bucket.
- **One secret = whole env (ADR-017):** `make secret-push` publishes `.env` → `nihonjung-env`.

## Master & content data (kana + kanji)
- **Kana** (hiragana/katakana) is canonical master data → seeded deterministically by
  `make seed-kana` (208 rows; folded into `make db-reset`). Not parsed, not LLM-generated.
- **Kanji** are **detected from the materials themselves** during ingestion (Unicode scan,
  `app/utils/japanese.py`) and recorded in `kanji` + `kanji_sources` — so the kanji set always
  matches our N5/N4 corpus. **Image cards** (`make ingest-kanji`) additionally fill readings,
  `meaning_id` and the mnemonic, and populate `vocab` with the card's compounds — extracted by a
  **multimodal Gemini** call inside the same ingest flow (`jobs/pipeline/kanji_card.py`), then
  **merged** into the detected rows (unions readings, never clobbers an edited mnemonic). The rest
  (`strokes`/`radicals`/`jlpt`/`pitch`) is left for the KANJIDIC2 enrichment loader (📝 planned).
  We **don't scrape jisho.org** (it's just JMdict/KANJIDIC2 — we load those directly). Full
  strategy: [`docs/21-reference-data-loader.md`](docs/21-reference-data-loader.md) §1.

## Dev cache
First ingest of `fileA.pdf` pages 3–15 calls LlamaParse and stores the raw JSON in
`raw_parses` keyed `fileA_page_3_to_page_15.pdf` (+ a params hash). Re-uploading the same
file+range is a **cache hit** — no LlamaParse call. Changing the range or parse params makes a
new cache entry. (Cache in Postgres; raw uploads in `backend/data/` — both gitignored.)

## Migrations
`alembic` migrations live in `migrations/versions/`, **timestamp-named** so `ls` sorts
oldest→newest, using `op.*` builders (never raw SQL). Create one with
`make revision m="add x"`. Convention details in [`CLAUDE.md`](CLAUDE.md).

# backend/40 — Content merge-back & chapter read

> **Status: core IMPLEMENTED (2026-06).** `VectorRepo.scroll_chunks` + `merge_back_service` +
> `GET /sources/{source_id}/markdown` and `GET /chapters/{lesson}/markdown` are live (dev parity with
> `/retrieve`: no auth dep yet, dev owner + the mandatory shared/owner visibility filter). The
> The `chapters` registry is live ([`38`](38-learning-content-model.md)); **`GET /chapters/{lesson}/markdown`**
> is still keyed by **Bab integer** (`lesson` = `sources.lesson`), not `chapter_id` UUID — generation
> and admin material preview resolve via `chapter_no`. Auth (`CurrentUserDep`) +
> optional Postgres cache are the remaining follow-ups (§6).

> Reconstruct a coherent **page / section / whole-
> chapter markdown** from the mergeable vector store (pgvector `chunks`, ADR-014/018) by `source_id` (+ optional page or
> section range). This is the capability you flagged as missing: we already merge *neighbors* for
> RAG ([`22`](22-rag-retrieval-service.md)), but there is **no API to read back a full chapter as one
> markdown document**. It is the **input to generation** ([`39`](39-content-generation-pipeline.md))
> and powers the admin material view ([FE 33](../../frontend/docs/33-admin-content-studio.md)).

---

## 1. Why this works (and why it's cheap)

Every chunk's payload already carries everything needed to rebuild the document without re-reading
the source PDF (ADR-014, [`09`](09-vector-store-pgvector.md) §3.5): `source_id`, `page`,
`section_path`, `chunk_index` (document order), `md` (full markdown), `table_html`, prev/next links.
So reconstruction is a **scroll + sort + join**, not a parse:

```
points where payload.source_id == :sid  (and optional page/section filter, and lang == :lang)
  → order by chunk_index
  → join md (insert page breaks / section headers as needed)
  → one markdown string (+ structured blocks)
```

No LLM, no GCS fetch, no re-parse. Visibility/owner filter is applied like every vector-store read
(ADR-009).

---

## 2. Service

```python
# app/services/merge_back_service.py
class MergeBackService:
    def __init__(self, vectors: VectorRepo): ...

    async def chapter_markdown(
        self, *, source_id: str, owner_id: str, lang: str = "id",
        page_from: int | None = None, page_to: int | None = None,
        section: list[str] | None = None,
    ) -> "ChapterDoc":
        points = await self.vectors.scroll_chunks(
            source_id=source_id, owner_id=owner_id, lang=lang,
            page_from=page_from, page_to=page_to, section=section,
        )                                   # visibility-filtered (ADR-009)
        points.sort(key=lambda p: p.payload["chunk_index"])
        return self._stitch(points)         # md join + page/section markers + blocks[]
```

- **`scroll_chunks`** on `VectorRepo` reads all matching `chunks` rows (a plain filtered
  `SELECT`, no vector needed) in document order with the mandatory owner/visibility filter;
  `page` ranges hit `ix_chunks_source_id` (see [`09`](09-vector-store-pgvector.md) §1, §4).
- **`_stitch`** concatenates `md` in `chunk_index` order, inserting `--- page N ---` markers and
  section headings from `section_path` transitions, and returns both the joined markdown and a
  `blocks[]` array (each block keeps `page`, `section_path`, `content_type`, `md`, `table_html`,
  `chunk_index`) so callers can render structurally (reader) or flatten (generator).
- Tables keep `table_html` so the reader can render them and the generator sees vocab tables intact
  (the curl's `言葉` tables are exactly the grounding the generator needs).

---

## 3. API

```jsonc
// GET /sources/{source_id}/markdown?lang=id&page_from=&page_to=&section=
//   → reader/generator input. Owner/visibility enforced. (auth required)
{
  "source_id": "uuid",
  "file_name": "MODUL SHOKYUU 1 FULL_page_16_to_page_26.pdf",
  "lang": "id",
  "page_from": 16, "page_to": 26,
  "markdown": "# Bab 2\n\nこれは何ですか …\n\n--- page 17 ---\n## 2. 言葉\n| これ | … |",
  "blocks": [
    { "chunk_index": 0, "page": 16, "section_path": [], "content_type": "text", "md": "Bab 2 …" },
    { "chunk_index": 2, "page": 17, "section_path": ["2. 言葉"], "content_type": "table",
      "md": "| これ | … |", "table_html": "<table>…</table>" }
  ]
}
```

A convenience **`GET /chapters/{lesson}/markdown`** (`lesson` = Bab integer, not `chapter_id` UUID)
resolves the chapter's `source_id`(s) (a Bab may map to >1 source file historically) and stitches
them in `(source order_index, chunk_index)` order into one chapter document — this is what
[`39`](39-content-generation-pipeline.md) consumes.

**Admin metadata backfill** — when ingest predates the chapters registry, missing `lesson` on chunk
chunks can be patched without re-ingest:

```jsonc
// POST /admin/sources/{source_id}/payload   { "lesson": 2, "jlpt": "N5" }
// 200 → { "source_id":"uuid", "updated_points": 42, "payload": { "lesson": 2 } }
```

Updates chunk payloads (via `VectorRepo.set_source_payload`; generated filter columns follow) and the Postgres `sources` row.

Both endpoints are **DB/vector reads only** (not token-metered). `lang` selects the per-language
`chunks` rows (ADR-016); ID is the default since materials are ID-first.

---

## 4. Consumers

| Consumer | Uses |
|----------|------|
| **Generation** ([`39`](39-content-generation-pipeline.md)) | whole-chapter markdown + blocks as grounding context; cites `chunk_index`→`evidence_chunk_ids` |
| **Reader** (F8 — won't ship; spec removed) | retired consumer — kept here for payload rationale only |
| **Tutor citations** ([`22`](22-rag-retrieval-service.md)) | a `SourceChip` opens the reader at `(source_id, page)` |

---

## 5. Acceptance criteria

- `chapter_markdown(source_id)` returns chunks in `chunk_index` order joined into one markdown with
  page markers. (`test_mergeback_order_and_pagebreaks`)
- The owner/visibility filter is always applied; a non-visible source yields empty/forbidden.
  (`test_mergeback_visibility`)
- `lang=id` vs `lang=en` returns the matching per-language records. (`test_mergeback_lang`)
- Tables retain `table_html`. (`test_mergeback_tables`)
- `/chapters/{id}/markdown` stitches multiple source files of one Bab in order. (`test_mergeback_chapter_multisource`)

---

## 6. Open questions
- Caching the stitched chapter markdown (it's stable until re-ingest) to skip repeated scrolls —
  small Postgres cache keyed by `(chapter_id, lang, ingest_version)`.
- Whether to expose raw `blocks` to the learner reader or only the rendered tokens (a11y/perf).

> Related: vector store [`09`](09-vector-store-pgvector.md) · RAG neighbor-expand
> [`22`](22-rag-retrieval-service.md) · generation [`39`](39-content-generation-pipeline.md) ·
> the retired reader (F8, spec removed).

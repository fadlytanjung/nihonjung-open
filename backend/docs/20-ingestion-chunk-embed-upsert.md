# backend/20 — Ingestion: Chunk → Embed → Upsert

> Stage 2: turn the IR ([`18`](18-ingestion-overview-and-job.md) §3) into **mergeable** chunks
> (ADR-014) and structured Postgres rows, then embed and upsert idempotently — chunks go to the
> pgvector `chunks` table (ADR-018), content to the content tables. This is where the "merge chunks back" capability is built — each chunk carries
> order, section, neighbor links, and full content.

---

## 1. Chunking strategy (section-aware + mergeable)

Goals: ~300–600 tokens per chunk, **never split a table or a heading off its content**,
respect `section_path`, and emit the linkage that lets us reconstruct later.

```mermaid
flowchart LR
    IR[IR blocks - ordered, section_path] --> G[Group by section + accumulate to token budget]
    G --> T{block is table?}
    T -->|yes| W[emit table as its own whole chunk]
    T -->|no| A[append to current chunk until ~500 tokens]
    A --> E[emit chunk]
    W --> E
    E --> L[link prev/next + set chunk_index + char offsets]
```

```python
# app/jobs/pipeline/chunk.py
from app.jobs.pipeline.ir import ParsedDocument, Block
from app.schemas.vector import ChunkPayload
from app.core.tokens import count_tokens          # tiktoken-style estimate

MAX_TOK, MIN_TOK = 500, 120
SKIP = {"header", "footer"}                        # page numbers etc. not retrievable

def chunk_document(doc: ParsedDocument, src) -> list[ChunkPayload]:
    chunks: list[dict] = []
    buf: list[Block] = []

    def flush():
        if not buf: return
        text = "\n".join(b.text for b in buf).strip()
        if not text: buf.clear(); return
        md = "\n\n".join(b.md or b.text for b in buf)
        chunks.append({
            "blocks": list(buf), "text": text, "md": md,
            "section_path": buf[0].section_path,
            "page": buf[0].page,
            "content_type": _content_type(buf),
            "table_html": buf[0].table_html if buf[0].type == "table" else None,
            "table_csv":  buf[0].table_csv  if buf[0].type == "table" else None,
            "bbox": [bb for b in buf for bb in b.bbox],
        })
        buf.clear()

    cur_section = None
    for b in doc.blocks:
        if b.type in SKIP: continue
        if b.section_path != cur_section:            # new section → flush boundary
            flush(); cur_section = b.section_path
        if b.type == "table":                        # tables are atomic chunks
            flush(); buf.append(b); flush(); continue
        buf.append(b)
        if count_tokens("\n".join(x.text for x in buf)) >= MAX_TOK:
            flush()
    flush()

    # second pass: attach order, char offsets, and prev/next linkage (mergeable core)
    return _finalize(chunks, doc, src)
```

```python
def _finalize(chunks, doc, src) -> list[ChunkPayload]:
    from app.repositories.vector_repo import chunk_point_id
    out, offset = [], 0
    ids = [chunk_point_id(str(src.id), i, c["text"]) for i, c in enumerate(chunks)]
    for i, c in enumerate(chunks):
        char_start = offset; offset += len(c["text"]) + 1
        out.append(ChunkPayload(
            source_id=str(src.id), owner_id=str(src.owner_id), visibility=src.visibility,
            file_name=src.file_name, file_hash=src.file_hash, lesson=src.lesson, jlpt=src.jlpt or "N4",
            grammar_points=_grammar_in(c), content_type=c["content_type"], lang=_lang(c["text"]),
            text=c["text"], md=c["md"], table_html=c["table_html"], table_csv=c["table_csv"],
            chunk_index=i, section_path=c["section_path"], block_ids=[b.id for b in c["blocks"]],
            prev_chunk_id=ids[i-1] if i > 0 else None,
            next_chunk_id=ids[i+1] if i < len(chunks)-1 else None,
            char_start=char_start, char_end=offset-1, page=c["page"], bbox=c["bbox"],
            parser=doc.parser, parser_version=doc.parser_version, ingested_at=_now(),
        ))
    return out
```

Result: a doc-order **linked list** of self-contained chunks. `expand_neighbors` /
`reconstruct_section` / `reconstruct_document` ([`09`](09-vector-store-pgvector.md) §3.5)
operate purely on this payload — no source-file re-read (ADR-014).

> **Merge-back invariant (tested):** concatenating every chunk of a `source_id` ordered by
> `chunk_index` reproduces the document's normalized content (minus skipped headers/footers).
> A test asserts round-trip coverage so retrieval can always rebuild context.

---

## 2. Structured extraction → Postgres rows

In parallel, pull `kanji`/`vocab`/`grammar_points`/`examples` from the IR (tables are gold for
vocab; headings name grammar points) and link each to its **evidence chunk** so the UI can
"show where this came from":

```python
# app/jobs/pipeline/extract.py
def extract_content(doc, chunks) -> ContentBundle:
    bundle = ContentBundle()
    chunk_of = _block_to_chunk_index(chunks)        # block.id → point id
    for b in doc.blocks:
        if b.type == "table" and _looks_like_vocab(b):
            for surface, reading, gloss_id in _parse_vocab_table(b):   # rows/csv
                bundle.vocab.append(Vocab(surface=surface, reading=reading, gloss_id=gloss_id,
                                          lesson=doc_lesson, evidence_chunk_id=chunk_of[b.id]))
        if b.type == "heading" and _is_grammar_heading(b):
            bundle.grammar.append(GrammarPoint(name=_grammar_name(b.text), lesson=doc_lesson,
                                               evidence_chunk_id=chunk_of[b.id]))
        if b.type in ("paragraph", "example") and _is_jp_example(b.text):
            bundle.examples.append(Example(ja=b.text, furigana=furigana_for(b.text),
                                           lesson=doc_lesson, evidence_chunk_id=chunk_of[b.id]))
    bundle.kanji = _collect_kanji(bundle)            # unique kanji across examples/vocab
    return bundle
```

`evidence_chunk_id` is a `chunks.id` → the row points back into the mergeable store
([`05-database-schema.md`](05-database-schema.md) §5, [`04-data-architecture.md`](04-data-architecture.md) §3).

---

## 3. Enrichment + embedding

```python
# enrich: canonical dictionaries + cached EN gloss
async def enrich(ctx, bundle) -> ContentBundle:
    for k in bundle.kanji:
        kd = ctx.refdata.kanjidic(k.char)            # readings, strokes, jlpt (doc 21)
        k.on_yomi, k.kun_yomi, k.strokes, k.jlpt = kd.on, kd.kun, kd.strokes, kd.jlpt
        k.pitch = ctx.refdata.kanjium(k.char)
        k.meaning_en = await ctx.llm.gloss_en(k.char, k.meaning_id)   # cached, Flash-Lite
    # vocab/grammar EN glosses likewise (cached)
    return bundle

# embed chunks in batches (cost-efficient)
async def embed_chunks(self, chunks) -> list[list[float]]:
    vecs: list[list[float]] = []
    for batch in _batched(chunks, 96):
        r = await self.client.embed(model=self.embed_model,
                                    contents=[c.text for c in batch],
                                    output_dimensionality=1536)        # MRL truncate
        vecs.extend(_l2_normalize(e.values) for e in r.embeddings)     # cosine-ready
    return vecs
```

- **Batched** embeddings (≈96/call) keep the dominant ingestion cost down.
- **MRL truncation to 1536** + L2-normalize → matches the collection config
  ([`09`](09-vector-store-pgvector.md) §1); fall back to 768 if the free tier is tight.
- EN glosses are generated **once** and cached in Postgres (data architecture §4).

---

## 4. Upsert (idempotent)

```python
# app/jobs/pipeline/upsert.py
async def upsert_all(ctx, src, chunks, vectors, bundle) -> None:
    from app.repositories.vector_repo import chunk_point_id
    points = [(chunk_point_id(str(src.id), c.chunk_index, c.text), v, c)
              for c, v in zip(chunks, vectors)]
    # 1) supersede prior version of this file (different file_hash), if any
    if src.superseded := await ctx.sources.prior_version(src):
        await ctx.vector.delete_source(str(src.superseded.id))
        await ctx.content.soft_supersede(src.superseded.id)
    # 2) write chunks (full mergeable payload, pgvector), then content rows, then status
    await ctx.vector.upsert(points)
    await ctx.content.upsert_bundle(src, bundle)     # kanji/vocab/grammar/examples (idempotent)
```

Order = `chunks` → content rows → `status=ready` ([`18`](18-ingestion-overview-and-job.md) §5); all
upserts are keyed (chunk id / `uq_*` indexes) so replay after a crash is safe.

---

## 5. What a stored chunk looks like (worked example)

From the sample's `## 1. …ながら…` section, a chunk's `payload` (jsonb):

```jsonc
{
  "source_id": "src_…", "owner_id": "usr_…", "visibility": "shared",
  "file_name": "module_bab26.pdf", "lesson": 26, "jlpt": "N4",
  "grammar_points": ["～ながら"], "content_type": "explanation", "lang": "mixed",
  "text": "Pola kalimat ini digunakan untuk … テレビを 見ながら、晩ごはんを 食べます。 …",
  "md": "## 1. K.Kerja₁ (bentuk ます) + ながら + K.Kerja₂\n\nPola kalimat ini …\n\nテレビを **見ながら**…",
  "chunk_index": 4, "section_path": ["1. K.Kerja₁ + ながら + K.Kerja₂"],
  "prev_chunk_id": "…3…", "next_chunk_id": "…5…",
  "char_start": 1840, "char_end": 2360, "page": 1,
  "bbox": [{ "page":1,"x":8.1,"y":190.6,"w":63.0,"h":3.8,"confidence":0.9 }],
  "parser": "llamaparse", "schema_version": 2, "ingested_at": "2026-…"
}
```

Retrieval can return just this chunk, or `expand_neighbors` to merge `…3…`/`…5…`, or
`reconstruct_section("1. …ながら…")` for the whole grammar explanation — all from the `chunks` table.

## 6. Open questions / to verify
- Token budget + table-handling tuning on real Bab pages (avoid over-merging mixed JP/ID).
- Embedding batch size + rate limits for `gemini-embedding-001`.
- Vocab-table detection heuristic vs. an LLM structured-extract pass (cost vs. recall).

> Refdata loaders: [`21-reference-data-loader.md`](21-reference-data-loader.md). Retrieval that
> uses the mergeable store: [`22-rag-retrieval-service.md`](22-rag-retrieval-service.md).

# backend/19 — Ingestion: Parse (parser-agnostic) + Furigana

> Stage 1 of the pipeline: a `ParserProvider` turns raw bytes into the **normalized IR**
> (ADR-013), then we normalize text and **regenerate furigana deterministically** (ADR-008).
> The provider is chosen by **`PARSER_PROVIDER`** (`llamaparse` default | `landingai`) — flip to
> Landing AI ADE when the LlamaParse quota is exhausted. Either output is treated as *input*,
> never as a contract: swapping it changes only the adapter, never the IR / chunker / `chunks` table
> schema. See §3b for the Landing AI adapter.

> **Implementation notes (dev slice, in `app/`):**
> - **Local page slicing:** for a PDF page range we slice the pages **locally** (`pypdf`) and
>   upload only that small slice (a 114 MB module → ~33 MB for 13 pages); the original page
>   numbers are restored via a `page_offset`. (Big full-file uploads cause read errors.) Images
>   are not sliced; page ranges are PDF-only.
> - **Dev file-cache:** the raw LlamaParse JSON is stored in Postgres `raw_parses`, keyed
>   `fileA_page_3_to_page_15.pdf` + a params hash. Re-uploading the same file+range is a cache
>   hit — no LlamaParse call. (Production keys by content hash; dev keys by name+range for speed.)
> - **Shape tolerance:** LlamaParse modes vary — handle `bbox` (list) **or** `bBox` (object),
>   `level` **or** `lvl` for headings, and strip `<mark>`/`<u>`/`<sub>` from text. The chunk
>   payload captures md + plain text + bbox + block types (see
>   [`20-ingestion-chunk-embed-upsert.md`](20-ingestion-chunk-embed-upsert.md)).
> - **Furigana (ADR-008)** regeneration is a later enrichment step — LlamaParse renders source
>   ruby as `<sub>…</sub>`; we don't trust it.

---

## 1. ParserProvider interface (ADR-013)

```python
# app/providers/parser.py
from typing import Protocol
from app.jobs.pipeline.ir import ParsedDocument

class ParserProvider(Protocol):
    name: str
    version: str | None
    async def parse(self, raw: bytes, *, mime: str, source) -> ParsedDocument: ...
```

The pipeline depends on this interface only. Registered impls today: `LlamaParseProvider`
(default) and `LandingAIProvider` (ADE/DPT-2, §3b) — selected by env in
`ingestion_service._parser()`. Each maps its native result into `ParsedDocument`; the cache key
includes a hash of the parser's `build_params` (which carries the parser identity), so switching
providers on the same file+range is a clean cache miss, not a stale hit.

---

## 2. LlamaParse result shape (observed)

From `data/raw/sample_llama_parse.json` (agentic layout, `parse_mode` agentic):

```jsonc
{
  "job": { "id": "...", "status": "SUCCESS", "tier": "..." },
  "items": {
    "pages": [
      {
        "page_number": 1, "page_width": 119.04, "page_height": 338.4, "success": true,
        "items": [
          { "type": "heading", "level": 2, "value": "1. K.Kerja₁ (bentuk ます) + ながら + K.Kerja₂",
            "md": "## 1. ...", "bbox": [{ "x":8.1,"y":190.6,"w":63.0,"h":3.8,
                                          "confidence":0.9,"label":"paragraph_title" }] },
          { "type": "text",  "value": "テレビを　**見ながら**、…", "md": "...", "bbox": [ … ] },
          { "type": "list",  "ordered": true, "md": "...", "items": [ … ] },
          { "type": "table", "rows": [ … ], "html": "<table>…", "csv": "…",
            "md": "| しょうせつか | 小説家 | Novelis |\n| --- | --- | --- |…", "bbox": [ … ] },
          { "type": "header", "md": "26\n27", "bbox": [ … ], "items": [ … ] }
        ]
      }
    ]
  },
  "metadata": { … }, "raw_parameters": { … }   // parser config (provenance)
}
```

Rich signal we keep: **type**, heading **level**, **bbox + confidence + label**, and tables
in **md / html / csv / rows** form. Bilingual content (JP + ID) and bold-marked target
phrases (`**見ながら**`) survive in `md`/`value`.

---

## 3. LlamaParse → IR adapter

```python
# app/providers/parser_llamaparse.py
from llama_cloud_services import LlamaParse
from app.jobs.pipeline.ir import ParsedDocument, Block, BBox

# LlamaParse item type → our BlockType
TYPE_MAP = {"heading": "heading", "text": "paragraph", "list": "list",
            "table": "table", "header": "header", "footer": "footer", "image": "image"}

class LlamaParseProvider:
    name = "llamaparse"
    def __init__(self, api_key: str, *, parse_mode="parse_page_with_agent"):
        self._client = LlamaParse(api_key=api_key, parse_mode=parse_mode, result_type="json")
        self.version = parse_mode

    async def parse(self, raw: bytes, *, mime: str, source) -> ParsedDocument:
        result = await self._client.aparse(raw, extra_info={"file_name": source.file_name})
        data = result.model_dump() if hasattr(result, "model_dump") else result
        pages = data["items"]["pages"]

        blocks: list[Block] = []
        page_sizes: dict[int, tuple[float, float]] = {}
        order = 0
        for pg in pages:
            pno = pg["page_number"]
            page_sizes[pno] = (pg.get("page_width", 0), pg.get("page_height", 0))
            for it in pg["items"]:
                btype = TYPE_MAP.get(it.get("type"), "paragraph")
                bbox = [BBox(page=pno, x=b["x"], y=b["y"], w=b["w"], h=b["h"],
                            confidence=b.get("confidence")) for b in (it.get("bbox") or [])]
                blocks.append(Block(
                    id=f"p{pno}:{order}", order=order, page=pno, type=btype,
                    text=_plain(it), md=it.get("md", ""),
                    level=it.get("level"), ordered=it.get("ordered"),
                    table_html=it.get("html"), table_csv=it.get("csv"), rows=it.get("rows"),
                    bbox=bbox, confidence=(bbox[0].confidence if bbox else None),
                    meta={"label": (it.get("bbox") or [{}])[0].get("label")},
                ))
                order += 1

        return ParsedDocument(
            source_id=str(source.id), file_hash=source.file_hash,
            parser=self.name, parser_version=self.version,
            page_count=len(pages), page_sizes=page_sizes, blocks=blocks,
        )

def _plain(item: dict) -> str:
    # prefer explicit value; fall back to md stripped of markdown emphasis/pipes
    return item.get("value") or _strip_md(item.get("md", ""))
```

- We **discard headers/footers** (page numbers like `26\n27`) from chunking but keep them in
  the IR (filtered later) — they're useful for page mapping, not for retrieval.
- **Tables** keep all three forms; `md` goes into the chunk payload (mergeable), `csv`/`html`
  help structured extraction (vocab tables → `vocab` rows).

> **Robustness:** the adapter tolerates missing keys (`.get`) and a parser that returns
> partial pages (`success: false`) — those pages are recorded with a low-confidence flag and
> can be re-parsed, rather than failing the whole document.

---

## 3b. Landing AI ADE → IR adapter

Drop-in alternate parser (`app/providers/parser_landingai.py`) for when LlamaParse is rate-
limited. Uses the official **`landingai-ade`** SDK (`AsyncLandingAIADE.parse`) — no raw REST.
Native shape (`data/raw/sample_landingai_parse.json`):

```jsonc
{
  "markdown": "…full doc…",
  "chunks": [
    { "id": "uuid", "type": "text",
      "markdown": "<a id='uuid'></a>\n\nVerifikasi…\n*   訓読み:-",
      "grounding": { "box": { "left":0.38,"top":0.03,"right":0.80,"bottom":0.49 }, "page": 0 } }
  ],
  "splits":  [ { "class": "page", "identifier": "page_0", "pages": [0], "chunks": ["uuid", …] } ],
  "grounding": { "uuid": { "box": {…}, "page": 0, "type": "chunkText", "confidence": 0.967 } },
  "metadata": { "page_count": 1, "job_id": "…", "version": "dpt-2-…" }
}
```

Mapping rules (the **only** ADE-specific knowledge in the codebase):

- **`type` → IR block:** `text/caption → paragraph`, `title/section_header → heading`,
  `table → table`, `figure/chart/image → image`. **Skip** `logo`, `page_header/footer`,
  `page_number`, `marginalia`, `key_value`, `form`.
- **Markdown markup is stripped** to plain text: `<a id='…'></a>` anchors and `<::…::>`
  figure/logo wrappers (dropping their `logo:` / `transcription of the content:` / `: figure`
  labels). A `figure`/`image` block is kept **only when it carries Japanese** (`has_japanese`) —
  ADE's English auto-descriptions of artwork would otherwise pollute the vectors.
- **Pages are 0-based** in ADE — restored to original numbers as `page = raw + 1 + page_offset`
  (LlamaParse is already 1-based, so its adapter adds only `page_offset`).
- **bbox** is normalized `0..1` `{left,top,right,bottom}` → IR `{x,y,w,h}` (`w=right-left`,
  `h=bottom-top`); `confidence` is read from the top-level `grounding[id]`.

Everything after the IR is byte-for-byte identical to the LlamaParse path: §4 normalize, §5
furigana, §6 sections, then chunk/embed/upsert ([`20`](20-ingestion-chunk-embed-upsert.md)).

---

## 4. Normalize (strip broken ruby) — ADR-008

```python
# app/jobs/pipeline/normalize.py
import re, unicodedata

RUBY_GARBLE = re.compile(r"([一-龯々]+)([ぁ-ん]+)(?=[、。\s]|$)")  # heuristic 漢字+misread-kana

def normalize_block(b: "Block") -> "Block":
    t = unicodedata.normalize("NFKC", b.text)
    t = t.replace("　", " ").strip()       # full-width space → space for tokenizing
    t = strip_inline_ruby(t)                    # remove scraped ruby that garbles (変へん→変)
    b.text = t
    return b
```

Scraped ruby from bilingual PDFs garbles (`変へん`); we strip it from `text` (used for
embedding + furigana regen) but keep the parser's `md` intact for display fidelity.

---

## 5. Furigana regeneration (deterministic) — ADR-008

```python
# app/jobs/pipeline/furigana.py
import fugashi
from app.jobs.pipeline.jmdict_furigana import lookup_reading   # JmdictFurigana table (refdata, doc 21)

_tagger = fugashi.Tagger()

def furigana_for(text: str) -> str:
    """Return a ruby map string: surface[reading] segments for kanji-bearing tokens."""
    out = []
    for w in _tagger(text):
        surface = w.surface
        if not _has_kanji(surface):
            out.append(surface); continue
        reading = lookup_reading(surface, w.feature) or _kata_to_hira(w.feature.kana or "")
        out.append(f"{surface}[{reading}]" if reading else surface)
    return "".join(out)
```

- **Morphology:** `fugashi`/MeCab (or SudachiPy) tokenizes; **JmdictFurigana** gives
  per-surface readings; ambiguous/compound readings are validated by Flash-Lite
  ([`23-gemini-model-router-and-prompts.md`](23-gemini-model-router-and-prompts.md)).
- The furigana string is stored on `examples.furigana`, surfaced in the reader and live
  transcripts, and powers "smart" furigana on the client.
- **Parser-independent:** because furigana runs on normalized plain `text`, switching parsers
  never affects reading correctness (ADR-008 consequence).

---

## 6. Section hierarchy (`derive_sections`)

```python
# app/jobs/pipeline/structure.py
def derive_sections(doc: "ParsedDocument") -> "ParsedDocument":
    stack: list[tuple[int, str]] = []          # (level, title)
    for b in doc.blocks:
        if b.type == "heading" and b.level:
            while stack and stack[-1][0] >= b.level: stack.pop()
            stack.append((b.level, b.text))
        b.section_path = [t for _, t in stack]  # e.g. ["1. ～ながら", "Pola kalimat"]
    return doc
```

`section_path` flows into every chunk's payload → enables `reconstruct_section` and section
windowing in RAG (ADR-014, [`09`](09-vector-store-pgvector.md) §3.5).

## 7. Open questions / to verify
- LlamaParse SDK call shape + `parse_mode` names + async API in the pinned version.
- Best ruby-garble heuristic vs. always-regenerate (measure on real Bab pages).
- Whether to keep `images` blocks (figures) and OCR them, or skip for MVP.

> Next: [`20-ingestion-chunk-embed-upsert.md`](20-ingestion-chunk-embed-upsert.md).

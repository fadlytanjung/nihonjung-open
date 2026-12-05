# backend/37 — Kanji data enrichment (LLM + web fill)

> **Status: implemented (core).** Fills missing reference data for a kanji glyph — `on_yomi`,
> `kun_yomi`, `meaning_en`/`meaning_id`, `strokes`, and example words — with a **structured LLM
> call** (ADR-015, via `providers/llm.py`), optionally **grounded by a few Tavily web snippets**.
> Motivated by glyphs like 勉 that landed in the DB with empty readings, so `/srs/check` returned
> `expected: []` (un-quizzable). Complements ingestion (doc 21) and kanji explain (doc 31).

---

## 1. Why
Our `kanji` rows fill opportunistically: a Unicode scan on PDFs creates the glyph row; card
extraction + KANJIDIC2/JMdict fill readings/strokes (doc 21). Glyphs seen only in passing (or from
cards without clean reading data) end up with **empty `on_yomi`/`kun_yomi`** — so they can't be
quizzed (production check has nothing to match) and the study sheet is bare. Enrichment is the
**on-demand fallback** that makes any glyph quizzable.

## 2. Boundaries (what it may and may not do)
- **Additive merge only.** Reuses the same rules as card extraction (`ContentRepo.merge_enrichment`
  → the `_union` / fill-empty-scalars / never-overwrite-`mnemonic_edited` logic): enrichment can
  **add** readings/meanings/examples but **never overwrites** owner- or material-sourced data. So a
  wrong LLM guess can't clobber a correct material gloss.
- **LLM via the provider only** (ADR-015) — `LLMProvider.structured(ExtractedKanji)`. No raw Gemini
  REST. We reuse the existing `ExtractedKanji` schema (it already has readings/meanings/strokes/
  mnemonic/compounds), so no new DTO.
- **Tavily is optional grounding, not authority.** `providers/tavily.py` returns a few snippets;
  an empty/!configured key → LLM-only. The prompt tells the model to use web context only when
  clearly correct and never to fabricate readings.
- **Cheap on the happy path.** A glyph that already has readings + a meaning is returned untouched
  (no tokens) unless `force=True`.

## 3. Flow
```mermaid
flowchart TD
  A["enrich(char)"] --> B{"already quizzable?"}
  B -->|yes, not forced| Z["return row (no LLM)"]
  B -->|no / forced| C["tavily.search_snippets (optional)"]
  C --> D["render kanji_enrich prompt (char + known + web)"]
  D --> E["LLMProvider.structured(ExtractedKanji)"]
  E --> F["ContentRepo.merge_enrichment — union readings, fill empty scalars, add example vocab"]
  F --> G["commit -> return updated KanjiOut"]
```

**Components:** prompt `app/prompts/kanji_enrich.md` · provider `app/providers/tavily.py` · service
`app/services/kanji_enrich_service.py` · merge `ContentRepo.merge_enrichment` · output schema
`schemas/content.ExtractedKanji` (reused).

## 4. Surface
| How | Entry | Notes |
|-----|-------|-------|
| **One glyph (API)** | `POST /kanji/{char}/enrich?force=` | **admin-only** (`require_role("admin")`) — it writes shared content. Returns the updated `KanjiOut`. |
| **Batch backfill** | `make enrich-kanji [ARGS="--limit 20"]` → `scripts/enrich_kanji.py` | sweeps all incomplete glyphs; `--char`, `--limit`, `--force`. |

`is_incomplete(row)` = no readings (`on_yomi` ∪ `kun_yomi` empty) **or** no meaning (`meaning_en`
and `meaning_id` both empty) — the bar for "can't quiz this."

### 4.1 Optional auto-trigger (not enabled)
The study path (`GET /kanji/{char}/study`) could lazily enrich an incomplete glyph on first view
(cached in the DB thereafter). Deliberately **not** wired yet: it would spend tokens on a GET and
on every incomplete glyph a user happens to open. Preferred path is the **batch backfill** (sweep
the catalog once) + the admin endpoint for one-offs. Revisit if a per-glyph "improve this card"
button is wanted in the UI (it would call the admin endpoint).

## 5. Settings
- `tavily_api_key` (`.env`; secret) — empty → LLM-only.
- `kanji_enrich_enabled` (default `true`) — master off-switch; when off, `enrich` is a no-op
  returning the current row.

## 6. Cost / safety notes
- Each enrich is one structured LLM call (+ ≤1 Tavily call). Not currently quota-metered (it's
  admin/batch, low volume) — **TODO if exposed to all users**: meter via `QuotaService.record_tokens`
  like the explain path (doc 31).
- Idempotent: re-running enriches only still-incomplete glyphs.
- The merge can only add, so repeated runs converge and never corrupt good data.

## 7. Acceptance criteria
- A glyph with empty readings (e.g. 勉) gains correct `on_yomi`/`kun_yomi` + `strokes` and becomes
  quizzable (`/srs/check` has expected readings). **Verified locally:** 勉 → `on=[ベン]`,
  `kun=[つと.める]`, `strokes=10`, `meaning_id=Belajar`, existing `meaning_en=study` preserved.
- A glyph that already has readings + meaning is returned without an LLM call (unless `force`).
- Enrichment never overwrites an existing reading/meaning/edited-mnemonic.
- No Tavily key → still enriches (LLM-only), no error.

---

> See also: ingestion / refdata [`21`](21-reference-data-loader.md) · kanji explain [`31`](31-kanji-rich-review.md)
> · LLM provider rule (ADR-015) [`02`](02-tech-stack-and-decisions.md) · card delivery
> [`36`](36-kanji-card-delivery-and-scheduling.md).

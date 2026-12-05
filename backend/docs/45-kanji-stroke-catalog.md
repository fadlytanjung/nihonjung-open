# backend/45 — Kanji stroke-order catalog (owned, hanzi-writer-shaped)

> **Status: implemented.** An owned catalog of per-glyph stroke-order data in hanzi-writer's shape,
> so the PWA stroke writer loads from **our api** instead of fetching the public CDN at runtime.
> Rows fill two ways: **lazily cached** from the hanzi-writer CDN on first request, and
> **pre-seeded from KanjiVG** for glyphs the CDN lacks (Japanese kokuji like 働/峠/込). Complements
> kanji study/explain (doc 31) and enrichment (doc 37).

---

## 1. Why
The writer previously fetched `cdn.jsdelivr.net/npm/hanzi-writer-data@2.0/<char>.json` from the
browser. Two problems: (1) it's an uncached cross-origin call on every glyph open, and (2) the
dataset is Chinese-derived — common **Japanese kokuji** (働 峠 込 辻 枠 匂 栃 …) simply **404**, so
those glyphs never animate. Owning the data lets us cache it once, serve it under auth, and **fill
the gaps from KanjiVG** (canonical Japanese stroke order, ~11k glyphs incl. all kokuji).

## 2. Data shape (hanzi-writer contract)
One row per character in `kanji_strokes`:
- `strokes: list[str]` — filled **outline** SVG paths (the visible stroke shapes the writer fills).
- `medians: list[list[[x,y]]]` — **centerline** sample points per stroke (drive the animation +
  the progressive reveal mask), one median list per stroke (lengths match).
- `rad_strokes: list[int] | None` — radical stroke indexes; **null** for us (the writer paints one
  pen colour, so it's cosmetically unused).
- `source: "hanzi-writer" | "kanjivg" | "manual"` — provenance.

Coordinates are in hanzi-writer's **~1024, y-up** box (origin bottom-left). The frontend maps the
wire `rad_strokes` → hanzi-writer's `radStrokes` at the api-client edge.

## 3. Flow
```mermaid
flowchart TD
  A["GET /kanji/:char/strokes"] --> B{"row in kanji_strokes?"}
  B -->|yes| Z["serve (no network)"]
  B -->|no| C["hanzi_writer.fetch_stroke_data (CDN)"]
  C -->|found| D["upsert source=hanzi-writer, commit"] --> Z
  C -->|404 / error| E["404 not_found -> client shows static glyph"]
```
KanjiVG rows are written **out of band** by the batch importer (§5), so at runtime kokuji are a
plain DB hit; the lazy CDN path only ever adds `source='hanzi-writer'` rows.

**Components:** model `app/models/content.KanjiStroke` · migration `0053_kanji_strokes` · provider
`app/providers/hanzi_writer.py` · repo `app/repositories/kanji_stroke_repo.py` · service
`app/services/kanji_stroke_service.py` · router `GET /kanji/:char/strokes` (`routers/kanji.py`) ·
schema `schemas/reader.KanjiStrokesOut`.

## 4. Endpoint
`GET /kanji/:char/strokes` — auth-gated (shared ref content, like `GET /kanji/:char`). Returns
`KanjiStrokesOut`; `404 not_found` when no source has the glyph. The handler commits only when the
call cached a fresh CDN row (`get_or_fetch` returns `fetched=True`).

## 5. KanjiVG seeding (the gap-fill)
`scripts/import_kanjivg_strokes.py` (`make import-kanjivg ARGS="…"`) converts KanjiVG SVGs to our
shape and stores them `source='kanjivg'`. Conversion (`scripts/kanjivg.py`, **dev-only** deps
`svgpathtools` + `shapely`, never imported by the app):
1. flatten each KanjiVG stroke path (a brush *centerline*) to a polyline,
2. transform KanjiVG(109, y-down) → hanzi-writer(1024, y-up): `x·s`, `s·(109−y)` where `s=1024/109`,
3. down-sample the centerline → `medians[i]`,
4. **buffer** the centerline by a fixed half-width (≈58) → the filled `strokes[i]` outline
   (round caps/joins, simplified to trim vertices).

Usage:
```bash
make import-kanjivg ARGS="働 峠 込"            # explicit glyphs
make import-kanjivg ARGS="--missing --gaps-only"  # every kanji-table glyph the catalog+CDN lack
make import-kanjivg ARGS="--char 働 --force"   # re-import one row
```
`--gaps-only` checks the CDN first and skips glyphs it already has (those self-cache at runtime), so
KanjiVG only fills true gaps. KanjiVG glyphs sit slightly inset vs. CDN ones (different source font)
— acceptable, since a user rarely sees both at once.

## 6. Notes / boundaries
- **No provider keys involved** — the hanzi-writer + KanjiVG sources are public CDNs; this is a
  caching proxy, consistent with ADR-004 (no third-party fetches from the browser).
- **Best-effort fetch** — a CDN outage/miss degrades to 404 → static glyph, never a 500.
- **Not token-/quota-metered** — no LLM involved.
- Radical-stroke detection is intentionally skipped (single pen colour). Revisit if the writer ever
  colours radicals differently.

## 7. Acceptance criteria
- A CDN-available glyph (e.g. 南) returns stroke data; the row is then a pure DB read (no second
  CDN call) and `source='hanzi-writer'`.
- A kokuji the CDN lacks (e.g. 働) returns `404` until seeded, then serves `source='kanjivg'` with
  the correct stroke count (働 → 13) after `make import-kanjivg ARGS="働"`.
- A glyph available nowhere returns `404 not_found`; the PWA shows the static glyph (no crash).
- Converted KanjiVG data renders with correct orientation (strokes drawn top→bottom, y-up box).

---

> See also: kanji rich review [`31`](31-kanji-rich-review.md) · enrichment [`37`](37-kanji-data-enrichment.md)
> · api contract [`10` §7.1](10-api-contract.md) · FE writer
> [`../../frontend/docs/27-feature-kanji-rich-review.md`](../../frontend/docs/27-feature-kanji-rich-review.md).

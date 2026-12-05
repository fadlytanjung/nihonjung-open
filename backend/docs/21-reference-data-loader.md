# backend/21 — Reference Data & Content Fill

> **How every non-vector table gets its rows.** The vector store fills from materials
> (ingestion). This doc covers the relational content — **kana**, **kanji**, **vocab**,
> **grammar** — plus the authoritative open dictionaries (**KANJIDIC2/JMdict/JmdictFurigana/
> kanjium**) that *enrich* them. The dictionaries are loaded once into `ref_*` tables and
> exposed via a `RefDataService` used by enrichment
> ([`20-ingestion-chunk-embed-upsert.md`](20-ingestion-chunk-embed-upsert.md) §3) and furigana
> ([`19-ingestion-parse-furigana.md`](19-ingestion-parse-furigana.md) §5).

---

## 1. Content-fill strategy — what fills each table

The guiding rule: **scope to our own materials (latest N5 + N4), use authoritative open data
for facts, and use the LLM only for what is genuinely ours** (Indonesian glosses, mnemonics)
or locked in images. Concretely, each content table fills from a different source:

| Table | Primary fill | Enrichment | Method | Status |
|-------|--------------|-----------|--------|:------:|
| `kana` | deterministic seed (gojūon + dakuten/handakuten + yōon, both syllabaries) | — | `scripts/seed_kana.py` | 🟢 implemented |
| `kanji` | **detection from ingested materials** (Unicode scan) → `kanji` + `kanji_sources`; **image cards** also fill readings/`meaning_id`/mnemonic via multimodal LLM | `strokes`/`jlpt`/`pitch` from **KANJIDIC2** (`strokes` also backfillable from KanjiVG, doc 45) | `app/utils/japanese.py` → `ContentRepo.record_kanji`; cards → `jobs/pipeline/kanji_card.py` → `ContentRepo.upsert_kanji_from_card` (both in `run_ingestion`); KANJIDIC2 fill (on/kun/meaning_en/strokes, empty-only) via `scripts/load_kanjidic.py` → `ContentRepo.fill_kanji_reference`, then LLM-translated `meaning_id` | 🟢 detect + card-fill + KANJIDIC2 (`load_kanjidic`) |
| `vocab` | **kanji-card compound tables** (右手/左右…) via multimodal LLM; later morphological tokenization of material text (`fugashi`/`unidic`) | `gloss_en` from JMdict; `gloss_id` from the card's own bilingual gloss | cards → `ContentRepo._upsert_vocab` (in `run_ingestion`); tokenization planned | 🟢 from cards / 📝 tokenization |
| `grammar_points` | LLM extraction from grammar material (structured output) | — | planned (doc 13) | 📝 spec |

### 1.1 Why **not** scrape jisho.org
Jisho is a *frontend* over the very datasets we already vendor — **JMdict + KANJIDIC2 +
RADKFILE** (EDRDG, CC BY-SA) and **KanjiVG** (stroke order). Scraping HTML is fragile,
rate-limited, and licence-grey; loading the source files (§2–4) gives the same data offline,
faster, and legally attributable. So "get it from jisho" resolves to "load KANJIDIC2/JMdict".

### 1.2 Why **not** pure-LLM extraction for facts
Readings, stroke counts and radicals are reference facts an LLM can hallucinate — take them
from KANJIDIC2. The LLM is reserved for (a) **Indonesian glosses / mnemonics** that are
material-specific, and (b) **extracting structure from image-only cards** (§1.4). This matches
the gloss precedence in §6: materials' own bilingual gloss → JMdict sense → Gemini (cached).

### 1.3 Scoping to N5/N4 — derive from materials, not a JLPT field
KANJIDIC2's `<jlpt>` is the **old pre-2010 4-level** JLPT; there is **no official N1–N5 kanji
list** (the Japan Foundation deliberately doesn't publish one). So we do **not** scope by a JLPT
field. Instead the kanji set = **the kanji that actually appear in our ingested N5/N4 materials**
(detected via Unicode scan). This is automatically "compatible with our materials" and naturally
bounds the set to a few hundred glyphs — matching the ~300-kanji span of the course. `kanji.jlpt`
remains internal-only grounding metadata (never shown in the UI — see root `CLAUDE.md`).

### 1.4 The image-only kanji cards (`~/Documents/Japanese/Kanji/**/*.png`) — 🟢 implemented
Each CETTA card is one kanji with its readings (訓読み/音読み), an Indonesian gloss, a mnemonic
illustration, and often a compound table (e.g. `bab8/Migi.png` = 右 → みぎ・ウ/ユウ "Kanan",
with 右手/左右/右目… on `Migi.2.png`). A kanji's data can span sibling images (base / `.1`
stroke-order / `.2` compounds), nested under `babN` chapter folders.

These ingest **through the same `POST /ingest/upload` API** as any material — the admin just
uploads; there is no special "card" mode. The normal **parse → chunk → embed → upsert** flow
runs (so the card text is searchable in `chunks` too), and *additionally*, because the source is an
image, `run_ingestion` calls `jobs/pipeline/kanji_card.py::extract_kanji_card`: the PNG bytes go
**straight to Gemini multimodal** via `LLMProvider.structured(KanjiCardExtraction)` (ADR-015 —
still LangChain `with_structured_output`, **no OCR step and no raw REST**), returning
`{char, on/kun, meaning_id, mnemonic, strokes, compounds[]}` per glyph shown (empty for a
non-card image).

`ContentRepo.upsert_kanji_from_card` then **merges** the result into the row detection already
created — it *unions* readings, fills empty scalars only, and never overwrites a
`mnemonic_edited` mnemonic (F4) — so a glyph first seen in a PDF gets enriched when its card is
later ingested, and re-ingests are idempotent. The compound table fills `vocab` (keyed
`surface+reading+lesson`). A card's only `kanji` rows are the **headwords the LLM returns** — we
do **not** Unicode-scan a card's OCR (§1.5), so incidental compound/label glyphs (輩 in 後輩, the
訓読み labels) don't pollute `kanji`; the compounds live in `vocab` instead, linked to the
headword via lesson/source. Walk the whole nested tree with `scripts/ingest_kanji_cards.py`
(`make ingest-kanji`); lesson is inferred from the `babN` folder. KanjiVG can still supply
scalable stroke-order SVGs where a crisp visual is needed. (Extraction prompt:
`app/prompts/kanji_card.md`.)

### 1.5 Detection mechanism (the "no kanji signal from the parser" gap)
The parser needs no kanji feature: kanji are the fixed Unicode block **CJK Unified Ideographs
`U+4E00–U+9FFF`** (+ Ext-A). `app/utils/japanese.py::extract_kanji()` scans the source-language
chunk text/markdown after chunking; `ContentRepo.record_kanji()` upserts new glyphs
(`ON CONFLICT DO NOTHING`, so enriched rows are never clobbered) and links each to the source +
lesson in `kanji_sources`.

**Scope by source type** (so the scan doesn't swamp the table): the Unicode scan + `record_kanji`
run for **PDF/lesson** sources — there, "every glyph in the corpus" is the intended set. For an
**image card** it does **not** run: a card's OCR is dense with incidental glyphs (the 訓読み/書き方
labels, CETTA branding, compound and example kanji), and recording them all buried the ~50 real
headwords under hundreds of bystanders. A card's `kanji` rows come solely from the multimodal
headword extraction (§1.4). Readings/strokes stay empty until the §4 loader enriches
them.

---

## 2. Reference sources & cadence

| Dataset | Format | Gives | License |
|---------|--------|-------|---------|
| KANJIDIC2 | XML | on/kun readings, stroke count, JLPT, radicals, meanings | CC BY-SA (EDRDG) |
| JMdict(_e) | XML | word senses (EN), POS | CC BY-SA (EDRDG) |
| JmdictFurigana | TSV | exact furigana segmentation per surface+reading | CC / MIT-ish |
| kanjium (accents) | TSV/SQLite | pitch-accent patterns | MIT |

Loaded **once** (and refreshed occasionally) by a Cloud Run Job — **not** in the request or
ingest path. Raw files are cached in GCS; parsed rows live in Postgres reference tables.

---

## 3. Reference tables (Postgres)

```sql
-- migration: reference data (read-mostly; populated by the loader job)
CREATE TABLE ref_kanjidic (
    char        text PRIMARY KEY,
    on_yomi     text[] NOT NULL DEFAULT '{}',
    kun_yomi    text[] NOT NULL DEFAULT '{}',
    meanings_en text[] NOT NULL DEFAULT '{}',
    strokes     integer,
    jlpt        text,
    radicals    text[] NOT NULL DEFAULT '{}',
    grade       integer
);
CREATE TABLE ref_jmdict (
    id          bigint PRIMARY KEY,             -- JMdict ent_seq
    surface     text NOT NULL,
    reading     text,
    senses_en   text[] NOT NULL DEFAULT '{}',
    pos         text[] NOT NULL DEFAULT '{}'
);
CREATE INDEX ix_ref_jmdict_surface ON ref_jmdict (surface);
CREATE TABLE ref_furigana (
    surface     text NOT NULL,
    reading     text NOT NULL,
    segments    jsonb NOT NULL,                 -- [{ruby, rt}] precise furigana spans
    PRIMARY KEY (surface, reading)
);
CREATE TABLE ref_pitch (
    surface     text NOT NULL,
    reading     text NOT NULL,
    pattern     text NOT NULL,                  -- e.g. "0", "1", "atamadaka"
    PRIMARY KEY (surface, reading)
);
```

> Reference tables are **global** (not per-user) and read-only at runtime; only the loader
> writes them. They are excluded from the visibility filter (no tenant data).

---

## 4. Loader job

> **Status:** the **KANJIDIC2 → `kanji`** fill is implemented as a focused script,
> `scripts/load_kanjidic.py` (`make load-kanjidic`): it downloads KANJIDIC2, fills
> `on_yomi`/`kun_yomi`/`meaning_en`/`strokes` **empty-only** via `ContentRepo.fill_kanji_reference`
> (kun affix `-` markers stripped, okurigana `.` kept), then LLM-translates the Indonesian
> `meaning_id` for glyphs that gained an English meaning but have none (ADR-015 structured call;
> `--no-translate` to skip). The broader `ref_*` tables + JMdict/furigana/pitch below remain 📝.

```python
# app/jobs/refdata.py  →  python -m app.jobs.refdata [--only kanjidic,jmdict,furigana,pitch]
import argparse, asyncio, gzip
from lxml import etree
from app.core.config import get_settings

async def load_kanjidic(ctx, raw: bytes) -> int:
    root = etree.fromstring(raw)                 # KANJIDIC2 is a single XML doc
    rows = []
    for ch in root.iter("character"):
        literal = ch.findtext("literal")
        rd = ch.find("reading_meaning/rmgroup")
        on  = [r.text for r in rd.findall("reading[@r_type='ja_on']")] if rd is not None else []
        kun = [r.text for r in rd.findall("reading[@r_type='ja_kun']")] if rd is not None else []
        meanings = [m.text for m in rd.findall("meaning") if not m.get("m_lang")] if rd is not None else []
        rows.append(dict(char=literal, on_yomi=on, kun_yomi=kun, meanings_en=meanings,
                         strokes=_int(ch.findtext("misc/stroke_count")),
                         jlpt=ch.findtext("misc/jlpt"), grade=_int(ch.findtext("misc/grade"))))
    await ctx.refdata.bulk_upsert("ref_kanjidic", rows, key="char")
    return len(rows)

async def load_furigana(ctx, raw: bytes) -> int:
    rows = []
    for line in raw.decode("utf-8").splitlines():      # "surface|reading|0:せい;1:..." TSV-ish
        surface, reading, spans = line.split("|", 2)
        rows.append(dict(surface=surface, reading=reading, segments=_parse_spans(spans, surface)))
    await ctx.refdata.bulk_upsert("ref_furigana", rows, key=("surface", "reading"))
    return len(rows)

# load_jmdict / load_pitch analogous (JMdict is large → stream with etree.iterparse)
async def load_jmdict(ctx, raw: bytes) -> int:
    count = 0
    for _, ent in etree.iterparse(io.BytesIO(raw), tag="entry"):   # streaming, low memory
        ... ; ent.clear()
    return count
```

- **Streaming** parse for JMdict (`iterparse` + `elem.clear()`) keeps memory bounded — it's
  large.
- **`bulk_upsert`** uses `INSERT … ON CONFLICT DO UPDATE` so reloads are idempotent.
- Files are downloaded to GCS first (`raw = await ctx.storage.download(...)`), decompressed
  (`gzip`) as needed.

---

## 5. RefDataService (runtime lookups)

```python
# app/services/refdata_service.py
from functools import lru_cache

class RefDataService:
    def __init__(self, repo): self.repo = repo

    async def kanjidic(self, char: str) -> "KanjidicRow | None":
        return await self.repo.get_kanjidic(char)              # ref_kanjidic by PK

    async def furigana(self, surface: str, reading: str | None) -> list[dict] | None:
        return await self.repo.get_furigana(surface, reading)  # exact segments

    async def jmdict_senses(self, surface: str) -> list[str]:
        return await self.repo.jmdict_senses(surface)          # EN senses for gloss seed

    async def pitch(self, surface: str, reading: str) -> str | None:
        return await self.repo.get_pitch(surface, reading)
```

- **Hot path caching:** enrichment touches the same kanji repeatedly within a source → an
  in-process `lru_cache`/dict around `kanjidic`/`furigana` cuts DB round-trips during a job.
- Used by: `enrich()` (kanji readings/strokes/jlpt/pitch, [`20`](20-ingestion-chunk-embed-upsert.md) §3),
  furigana regen ([`19`](19-ingestion-parse-furigana.md) §5), and the reader's tap-to-define.

---

## 6. Gloss precedence

When building `meaning_en`/`gloss_en`, precedence is: **materials' own bilingual gloss** →
**JMdict sense** → **Gemini-generated** (cached). The ID gloss comes from the bilingual
materials; EN falls back through this chain so we rarely pay for generation
([`04-data-architecture.md`](04-data-architecture.md) §4).

## 7. Open questions / to verify
- Exact current download URLs + license attribution surface (must credit EDRDG + KanjiVG).
- JMdict size vs. loading only entries whose surface uses our detected kanji set (keeps
  `ref_jmdict` small + material-scoped, per §1.3).
- Whether to ship a prebuilt reference dump (faster cold setup) vs. always loading from source.
- Card-extraction (§1.4) is per-image and merges into detected rows (resolved). Open: whether to
  batch a kanji's sibling images (base/`.1`/`.2`) into one call instead of relying on the DB merge
  to accumulate them, and how to dedupe multi-kanji chart images.

> Next: [`22-rag-retrieval-service.md`](22-rag-retrieval-service.md).

# backend/39 — Chapter content generation pipeline

> **Status: implemented (2026-06).** Sync **inline** run today: `POST …/generate` returns **`200` +
> `GenerationRunOut`** when finished (not 202 poll-only). **Audio synthesis deferred in v1**
> (`audio` defaults `false`; player uses `GET /lessons/tts`). The **admin-triggered, per-chapter**
> (LangGraph) that fills the exercise bank ([`38`](38-learning-content-model.md)) from a chapter's
> ingested material. You **upload a chapter, then trigger generation for that chapter** with explicit
> params (how many of each type, language(s), audio) — never "ingest one 300-page file and let the
> LLM decide everything." Grounded in the reconstructed chapter markdown
> ([`40`](40-content-merge-back-and-chapter-read.md)); all LLM access via `providers/llm.py`
> (ADR-015). Output is **structured, validated, idempotent, incremental**.

---

## 0. The AI capability (one chapter, one button → the whole bank)

> This is the **core AI of the product.** After a chapter is ingested, the admin clicks **one
> button — "Generate"** — and a single LangGraph agent run produces **everything a learner needs for
> that chapter**, grounded in the chapter's own material:

| The single "Generate" run produces… | from |
|--------------------------------------|------|
| **Questions of every type** — MCQ, match-pairs, build-sentence, translate, listen, speak, fill-blank, transform | the chapter markdown (merge-back, [`40`](40-content-merge-back-and-chapter-read.md)) + extracted vocab/kanji/grammar |
| **Bilingual explanations** (ID + optional EN) with **romaji always** | grounded LLM, romaji regenerated deterministically |
| **Pronunciation audio** for every spoken/listening item (+ a SLOW variant) | Google TTS (Chirp 3 HD) synth → shared `audio_assets` cache |
| **Answer keys + accepted-answer sets** (the private `grading`) | structured output, validated |
| **Provenance** (`source_id` + `evidence_chunk_ids` + page) per item | the chunks it grounded on |
| **Difficulty + ordering** (the chapter's learning sequence) | `difficulty`/`position`/`skill` |

So the human effort is **upload a chapter → press Generate → review**. No hand-authoring of questions,
no per-load LLM. The agent does the authoring once; the bank serves it forever at DB cost
([`38`](38-learning-content-model.md) §1). Generation is a **separate step from ingestion** (two
buttons: *Ingest* then *Generate*) so you can ingest reference material that never becomes questions
(e.g. a kanji card) without spending generation tokens.

> We are intentionally **not** over-architecting this section — the point is to make explicit that the
> system **can generate the entire item bank with one action**, grounded and reviewable. The flow,
> validation, idempotency, cost, and audio detail follow.

---

## 1. Operating model (the firm constraints)

1. **Chapter-scoped.** One run targets exactly one `chapter_id` (one Bab). Upload → ingest →
   generate, chapter by chapter. The run never spans chapters or "discovers" how many chapters a
   file has.
2. **Explicit budget.** The caller sets `counts_by_type` (e.g. `{mcq: 8, match_pairs: 4,
   build_sentence: 4, listen_choose: 3, speak_repeat: 3}`). The run generates **up to** that many
   per type, grounded in the chapter.
3. **Language mandatory, default ID.** `langs` defaults to `["id"]`. If omitted entirely →
   `["id","en"]` (mirror). Materials are ID-only, so `en` mirrors `id` text; JA + romaji shared
   ([`38`](38-learning-content-model.md) §5.1).
4. **Audio deferred in v1.** `GenerateParams.audio` defaults to **`false`** (text-first). When
   `audio=true`, the run synthesizes + caches TTS for every JA
   prompt/sentence that a `listen_*`/`speak_*`/audio-bearing item needs (§5).
5. **Incremental + idempotent.** Re-running tops up toward the budget and **never duplicates** an
   equivalent item, and **never overwrites `edited=true`** items ([`38`](38-learning-content-model.md) §5.4).
6. **Admin-only + metered as generation** (not on the learner hot path). Cost recorded on the run.

---

## 2. Flow

```mermaid
flowchart TD
  A["POST /admin/chapters/:id/generate (params)"] --> B["create generation_runs row (status=running)"]
  B --> C["merge-back: reconstruct chapter markdown (doc 40)"]
  C --> D["plan: pick spans/skills + per-type budget"]
  D --> E["generate structured exercises (LLM, grounded)"]
  E --> F["validate: schema + answer sanity + romaji + dedupe"]
  F --> G["mirror to EN if langs includes en"]
  G --> H["synthesize + cache audio assets (doc 38 audio_assets)"]
  H --> I["upsert into exercises (skip dupes, keep edited)"]
  I --> J["finalize run: totals + est_cost, status=done"]
```

Each box is a LangGraph node in `app/services/generation_graph.py`; the orchestration service is
`app/services/content_generation_service.py`. The run is **resumable per node** and writes partial
progress so a failure mid-chapter doesn't lose finished items.

---

## 3. API

```jsonc
// POST /admin/chapters/{chapter_id}/generate     (admin only)
// req
{
  "counts_by_type": { "mcq": 8, "match_pairs": 4, "build_sentence": 4,
                       "listen_choose": 3, "speak_repeat": 3, "translate_word": 4 },
  "langs": ["id"],            // omit → ["id","en"]; default when present is ID-only
  "audio": false,             // default false — TTS bank synthesis deferred; player uses GET /lessons/tts
  "level": "N5",              // internal grounding tag only
  "mode": "topup"             // "topup" (default, incremental) | "rebuild" (archive non-edited, regenerate)
}
// 200 → inline run finished (or failed); returns GenerationRunOut
{ "id":"uuid","chapter_id":"uuid","status":"done",
  "params": { ... },
  "totals": { "created": 22, "updated": 0, "skipped": 4, "audio_synth": 0, "est_cost_usd": 0.18 },
  "error": null, "finished_at": "..." }
```

```jsonc
// GET /admin/generation-runs/{run_id}     → same shape (for re-fetch)
// GET /admin/chapters/{chapter_id}/runs   → list runs for a chapter
```

Generation is **inline** for now (admin, low volume). A chapter can take tens of seconds (LLM).
The admin UI shows the returned run + can list prior runs ([FE 33](../../frontend/docs/33-admin-content-studio.md)).

**Additional admin routes** (`app/routers/admin_content.py`):

```jsonc
// POST /admin/chapters                              → get-or-create chapter (ChapterIn)
// POST /admin/chapters/{id}/autofill-title-en     → LLM backfill title_en from title_id
// POST /admin/chapters/{id}/publish | /unpublish    → draft ↔ published (≥1 active exercise to publish)
// GET  /admin/chapters | /admin/chapters/{id}       → list/detail (+ exercise_count, material_source_count)
// GET  /admin/chapters/{id}/material?lang=id        → sources + markdown preview (what generation grounds on)
// GET  /admin/chapters/{id}/exercises?status=active&offset=&limit=   → offset-paginated bank
// POST /admin/chapters/{id}/backfill-evidence     → legacy page-N refs → chunk ids (evidence_resolve)
```

`POST /admin/chapters` registers/links a chapter to its `sources.lesson` (Bab).

---

## 4. Generation node (structured + grounded)

- **Input context:** the reconstructed chapter markdown (vocab tables, grammar notes, dialogues,
  exercises already in the textbook) from [`40`](40-content-merge-back-and-chapter-read.md), plus the
  chapter's `vocab`/`kanji`/`grammar_points` rows already extracted at ingest. The model is told to
  **ground every item** in this context and emit the `evidence_chunk_ids` it used (ADR-013/014).
- **Structured output:** `LLMProvider.structured(GeneratedChapter)` where `GeneratedChapter` is a
  list of the discriminated `ExerciseSpec` union (one variant per type, [`38`](38-learning-content-model.md) §4.2),
  each with `content`, `grading`, `explanation_{id,en}`, `explanation_romaji`, `evidence_chunk_ids`.
  **No raw Gemini REST** (ADR-015). Prompts: `exercise_author.md` → `exercise_explain.md`
  (versioned via `generation_graph.prompt_version()`); shapes in `exercise_spec.md` ([`23`](23-gemini-model-router-and-prompts.md)).
- **Romaji + furigana** are **regenerated deterministically** server-side (kuroshiro/fugashi,
  ADR-008) from the JA the model produced — never trusted from the model — then stored. This both
  enforces §5.2 of [`38`](38-learning-content-model.md) and keeps romaji correct.
- **Evidence resolve:** `app/services/evidence_resolve.py` maps legacy `page-N` refs and chunk
  hints to stable chunk ids at generation time; `POST /admin/chapters/{id}/backfill-evidence`
  re-resolves legacy rows on existing exercises (`evidence_backfill_service`).
- **Validation gate** (`app/services/exercise_validate.py`), before persist:
  - schema valid for the type; exactly one correct answer (or a well-formed answer set/order);
  - distractors distinct from the answer; tokens for `build_sentence` actually compose the answer;
  - JA present ⇒ romaji present; bilingual fields present for each requested lang;
  - **answer sanity:** the answer/readings appear in (or are consistent with) the grounding context;
  - **dedupe:** a normalized fingerprint (`type` + normalized stem/JA + answer) not already in the
    chapter. Failures are dropped (logged on the run), not stored — generation tops up to budget.

---

## 5. Audio synthesis (v1)

- For each item needing audio, collect the JA phrase(s) → for each, compute the
  `audio_assets.text_hash` (voice+model+speed+normalized text). **Cache hit ⇒ reuse** the asset
  (no TTS call); miss ⇒ synthesize via `providers/google_tts.py` ([`31`](31-kanji-rich-review.md) §6),
  upload to GCS, insert `audio_assets`, link its id into the item's `content`.
- Speed follows the length curve from [`31`](31-kanji-rich-review.md) §6.4; a "SLOW" variant (≈0.7)
  for listening items (IMG_2803) is a second asset at a different speed (different hash).
- Word-by-word timings (`audio_assets.words`) are **nice-to-have** — populated only if the TTS
  provider returns alignment; otherwise null and the player falls back to whole-phrase playback.
- Audio is the dominant cost lever: `audio=false` makes a fast text-only pass; a later run with
  `audio=true` backfills clips for existing items (topup recognizes missing `audio_asset_id`).

---

## 6. Incrementality & rebuild

- **`topup` (default):** read existing active items per type, generate only the deficit toward
  `counts_by_type`, dedupe against existing, keep all `edited=true`. Safe to run repeatedly.
- **`rebuild`:** archive (`status='archived'`) all non-edited active items for the chapter, then
  generate fresh to budget. Edited items survive (manual wins). Used when the source material or
  the prompt version changed materially.
- Every run is recorded (`generation_runs`) with params + totals + est cost, so the admin sees
  exactly what each generation did and what it cost ([FE 33](../../frontend/docs/33-admin-content-studio.md)).

---

## 7. Cost, safety, determinism

- **Metered as `content_generation`** (`usage_events.operation`) against the admin's quota
  ([`12`](12-security-and-quota.md)); est cost written to the run. Not on any learner request.
- **Model routing:** Flash for bulk item generation; Pro optionally for grammar-heavy explanations
  ([`23`](23-gemini-model-router-and-prompts.md)).
- **Determinism:** prompt is versioned (`prompt_version` recorded); regeneration is gated by dedupe
  + edited-protection so output converges instead of churning.
- **Tenant/visibility:** generation reads only chapter material the admin owns/can see (ADR-009 on
  the merge-back read).

---

## 8. Acceptance criteria

- Generating chapter N with `{mcq:8}` creates ≤8 active mcq items, all grounded (non-empty
  `evidence_chunk_ids`), all with bilingual ID(+EN) text and romaji. (`test_generate_mcq_grounded`)
- Omitting `langs` produces both ID and EN; setting `["id"]` produces ID only. (`test_generate_lang_default`)
- Re-running `topup` adds no duplicates and preserves an `edited=true` item. (`test_generate_topup_idempotent`)
- `audio=true` synthesizes once per unique phrase and reuses the cache on re-run. (`test_generate_audio_cache`)
- An item failing answer-sanity/romaji validation is dropped, not stored; the run logs it. (`test_generate_validation_drop`)
- A run records params + totals + est_cost. (`test_generation_run_totals`)

---

## 9. Open questions
- Lesson sub-segmentation within a chapter (auto-grouping items into Duolingo-style sub-lessons) —
  deferred; `position`/`skill`/`difficulty` already support it without reshape.
- Cross-chapter spaced interleaving of exercises into SRS — deferred to personalization.
- Whether `speak_repeat` audio should be a distinct voice from the kanji voice (`ja-JP-Chirp3-HD-Kore`) — config in [`23`](23-gemini-model-router-and-prompts.md)/[`31`](31-kanji-rich-review.md).

> Next: merge-back [`40`](40-content-merge-back-and-chapter-read.md) · model [`38`](38-learning-content-model.md)
> · contract [`10`](10-api-contract.md) · admin UI [FE 33](../../frontend/docs/33-admin-content-studio.md).

# backend/38 — Learning content model (the shared exercise bank)

> **Status: implemented (2026-06).** The data foundation for the **Lessons** feature:
> a **shared, pre-generated bank** of typed exercises + bilingual explanations + an audio library,
> organized by **Chapter (Bab)**, filled by the per-chapter generation pipeline
> ([`39`](39-content-generation-pipeline.md)), served without per-answer LLM cost
> ([`42`](42-lessons-delivery-api.md)), and improved via a feedback loop
> ([`41`](41-content-review-and-improvement.md)). Source markdown is reconstructed via merge-back
> ([`40`](40-content-merge-back-and-chapter-read.md)).
>
> **Supersedes** the on-demand drill model: the legacy `exercises`, `drill_sets`, `drill_items`
> tables and the `drill_type` enum (schema [`05`](05-database-schema.md) §5/§7, handlers
> `13-rest-tutor-grammar.md`, removed) are **retired** — see §7. The RAG tutor (`/tutor/ask`,
> [`22`](22-rag-retrieval-service.md)) stays as a separate Q&A surface.

---

## 1. Why a bank (not LLM-per-load)

Rendering a lesson by calling an LLM on every page load burns tokens on every learner, every
session, forever — and gives non-deterministic, un-reviewable content. Instead we **generate once
per chapter into Postgres**, review/correct it, and serve it as plain DB reads:

- **Cost:** LLM tokens are spent only at **generation** and **improvement** time (admin-triggered,
  low volume), never on the hot path. Grading is a DB/normalized-string compare; speech is STT +
  kana-normalize (reuse [`24`](24-srs-fsrs-service.md)/[`31`](31-kanji-rich-review.md)).
- **Quality:** every item is inspectable, correctable, and versioned. Wrong readings/answers are
  fixed per-item (manual or AI), not re-rolled blindly ([`41`](41-content-review-and-improvement.md)).
- **Determinism:** the same chapter yields the same served content until we regenerate/improve it.

> The only optional runtime LLM call is a **cached** "ask why" follow-up (§5.4) — one call per
> (exercise, lang, question), stored thereafter.

---

## 2. Hierarchy & key concepts

```
Level (internal: N5/N4 — NEVER shown in UI, per the no-JLPT rule)
 └── Chapter (Bab)            ← the visible path unit; ordered by order_index
      └── Exercise (bank item) ← typed, shared, bilingual, difficulty-ordered
           ├── options/tokens/pairs (in `content` JSONB)
           ├── explanation (bilingual, romaji mandatory)
           └── audio asset(s)  (shared TTS library)
```

- **Level** is grounding/ordering metadata only (mirrors `kanji.jlpt`); copy stays level-free.
- **Chapter** = `sources.lesson` (Bab). One chapter may have been ingested as several page-range
  files historically; going forward chapters are uploaded **one at a time** ([`39`](39-content-generation-pipeline.md)).
  A `chapters` registry decouples the learning path from individual source files.
- **Exercise** is the unit a learner answers. It is **shared** (like `kanji`/`vocab`), not per-user;
  per-user state lives in `exercise_attempts` + `exercise_feedback`.
- **Language:** Indonesian (`id`) is mandatory/default (materials are ID-only); English (`en`) is an
  optional mirror. Localized columns are bilingual (`*_id` / `*_en`); **Japanese + romaji are shared**.

---

## 3. Exercise types (v1)

`exercise_type` enum (owned by a migration; `create_type=False` per ADR-006):

| type | learner does | grading | audio | screenshot ref |
|------|--------------|---------|-------|----------------|
| `mcq` | **sentence-completion**: fill a JA blank from JA options (never a meaning/translation quiz) | DB: chosen == correct index | optional | IMG_2804 |
| `match_pairs` | tap matching word ↔ JA pairs | DB: all pairs matched | optional | IMG_2799–2801 |
| `translate_word` | type the JA for a prompt/image | DB: normalized JA match (alias set) | optional | IMG_2804 |
| `build_sentence` | arrange word tiles into a sentence | DB: token order == answer (accept variants) | optional | IMG_2803 |
| `listen_choose` | hear audio → pick/assemble | DB match | **required** | IMG_2803 |
| `speak_repeat` | repeat the phrase aloud | STT + kana-normalize (reuse F5) | **required (prompt)** | IMG_2801/2802 |
| `fill_blank` | type the missing particle/word | DB: normalized match | optional | — |
| `transform` | conjugate/transform a form | DB: normalized match | optional | — |

Each type's structure lives in `exercises.content` (JSONB, §4.2) with a Pydantic discriminated
union (`schemas/exercise.py`) so generation and serving share one validated shape. New types =
add an enum value + a `content` variant + a renderer ([FE 32](../../frontend/docs/32-feature-lesson-player.md));
no schema reshape.

---

## 4. Tables

DDL is normative. **One table per migration file**, `op.*` builders only, timestamp-named
(rule 11). Enums created in their own migration (`create_type=False` on columns).

### 4.1 `chapters` — the learning-path registry

```sql
CREATE TABLE chapters (
    id            uuid PRIMARY KEY,
    level         text NOT NULL DEFAULT 'N5',     -- internal grounding only; never in UI
    chapter_no    integer NOT NULL,               -- Bab (matches sources.lesson)
    title_id      text,                            -- "Bab 2 — Ini apa?" (ID)
    title_en      text,
    order_index   integer NOT NULL,               -- path order across the whole course
    status        text NOT NULL DEFAULT 'draft',  -- draft | published
    created_at    timestamptz NOT NULL DEFAULT now(),
    updated_at    timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX uq_chapters_level_no ON chapters (level, chapter_no);
CREATE INDEX ix_chapters_order ON chapters (order_index);
```

### 4.2 `exercises` — the bank (shared)

```sql
CREATE TABLE exercises (
    id                uuid PRIMARY KEY,
    chapter_id        uuid NOT NULL REFERENCES chapters(id) ON DELETE CASCADE,
    type              exercise_type NOT NULL,
    skill             text NOT NULL,              -- vocab | grammar | kanji | listening | speaking | reading
    difficulty        smallint NOT NULL DEFAULT 2 CHECK (difficulty BETWEEN 1 AND 5),
    position          integer NOT NULL DEFAULT 0, -- intra-chapter order (difficulty-first)
    -- Type-specific payload (stem, options, tokens, pairs, audio refs, correct answer).
    -- Localized text is bilingual inside; Japanese + romaji are shared. Validated by the
    -- discriminated union in schemas/exercise.py.
    content           jsonb NOT NULL,
    -- Normalized grading spec the server compares against (kept out of `content` so it is never
    -- shipped to the client): {mode, answer | answer_set | order, alias_table?}.
    grading           jsonb NOT NULL,
    -- Primary explanation, bilingual; romaji MANDATORY (rendered for all JA in the body).
    explanation_id    text,
    explanation_en    text,
    explanation_romaji text,                       -- spaced, sentence-cased (see 31 §7.5)
    -- Provenance back to the learner's materials (trust + the reader jump):
    source_id         uuid REFERENCES sources(id) ON DELETE SET NULL,
    evidence_chunk_ids text[] NOT NULL DEFAULT '{}',  -- chunks.id values used to ground it
    page              integer,
    -- Generation + review bookkeeping:
    generation_run_id uuid REFERENCES generation_runs(id) ON DELETE SET NULL,
    model             text,                         -- the LLM that authored it
    status            text NOT NULL DEFAULT 'active', -- active | flagged | archived
    edited            boolean NOT NULL DEFAULT false, -- true ⇒ regeneration must NOT overwrite (like mnemonic_edited)
    version           integer NOT NULL DEFAULT 1,
    created_at        timestamptz NOT NULL DEFAULT now(),
    updated_at        timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_exercises_chapter ON exercises (chapter_id, position) WHERE status = 'active';
CREATE INDEX ix_exercises_type ON exercises (type);
CREATE INDEX ix_exercises_status ON exercises (status);
```

> **`content` vs `grading`:** the client receives `content` (minus answers) for rendering; the
> server keeps `grading` private and decides correctness. Generation produces both; a manual edit
> updates both atomically (§ [`41`](41-content-review-and-improvement.md)).

Real `content`/`grading` shapes (authoritative source: `app/prompts/exercise_spec.md` +
`app/services/exercise_validate.py`; the learner DTO strips answer-revealing keys, see
[`42`](42-lessons-delivery-api.md) §4 and `schemas/lesson.py::ExerciseOut`):

```jsonc
// mcq — SENTENCE-COMPLETION (token map + blank_index + options; never a meaning quiz). The UI tiles
//        the sentence, blanks tokens[blank_index] (masked to "___"), and shows options below.
//        `options[answer].id` == tokens[blank_index]; ja stripped from ExerciseOut.
content { "tokens":["きょう","は","とても","さむい","です"],
          "token_romaji":["kyou","wa","totemo","samui","desu"], "blank_index":3,
          "ja":"きょうは とても さむい です。",
          "options":[{"id":"さむい"},{"id":"さむく"},{"id":"さむくて"}], "romaji":"..." }
grading { "answer": 0 }                                   // index in options that fills the blank
// fill_blank — the WHOLE sentence as a token map + `blank_index`; the UI tiles every token and turns
//   the blank into an input. ExerciseOut MASKS tokens[blank_index]→"___" (and its romaji→"") and
//   drops `ja`/`romaji`, so the answer never ships. (Legacy items may instead carry `sentence_id`.)
content { "tokens":["わたし","は","インドネシア人","じゃ","ありません"],
          "token_romaji":["watashi","wa","indoneshiajin","ja","arimasen"],
          "blank_index":3, "ja":"わたしは インドネシア人じゃ ありません。", "romaji":"..." }
grading { "answer_set": ["じゃ","では"] }     // MUST contain tokens[blank_index]; tokens must rebuild ja                  // normalized match (kana/long-vowel tolerant)
// match_pairs — meaning side is left_id/left_en (left_en REQUIRED when en is in langs); JA carries reading + romaji.
content { "pairs":[ {"ja":"学生","reading":"がくせい","romaji":"gakusei","left_id":"Mahasiswa","left_en":"Student"}, ... ] }
grading { }                                                // identity map (each left ↔ its own ja)
// build_sentence — `translation_id` (the assembled JA answer) is stripped from ExerciseOut.
content { "prompt_id":"Susun kalimat: Saya mahasiswa.","tokens":["学生","わたし","です","は"],
          "token_romaji":["gakusei","watashi","desu","wa"], "translation_id":"わたしは 学生です。" }
grading { "order": [1,3,0,2] }                             // token indices (accept variants via `orders`)
// translate_word — Indonesian/English cue, type the JA. image_asset_id nullable.
content { "prompt_id":"makanan","prompt_en":"food","image_asset_id":null }
grading { "answer_set": ["たべもの","食べ物"] }
// listen_choose — assemble after audio; audio attached post-generation (null in v1).
content { "tokens":["スペイン","ご","の"],"token_romaji":["supein","go","no"],"audio_asset_id":null }
grading { "order": [0,1,2] }
// speak_repeat — the JA phrase IS the prompt (shown + said aloud).
content { "ja":"三十一日にパーティーがあります","romaji":"...","audio_asset_id":null }
grading { "expected": "三十一日にパーティーがあります" }       // STT → kana-normalize compare
// transform — conjugate/change form. The base is also tiled (tokens + token_romaji).
content { "base":"たべる","tokens":["たべる"],"token_romaji":["taberu"],
          "instruction_id":"Ubah ke bentuk ます","romaji":"taberu" }
grading { "answer_set": ["たべます","食べます"] }
```

> **Token map (the display contract).** Every type that shows a JA sentence/phrase carries aligned
> `tokens` + `token_romaji` (1:1, kanji kept whole) so the client renders one tile per word with its
> romaji above and colors tiles live (speak), drags them (build/listen), or blanks one (fill_blank
> via `blank_index`). `match_pairs` carries `romaji` (and `reading` for kanji↔kana) on the `ja`
> side. Generation produces the map; **delivery has no tokenizer** (regenerate a chapter to backfill
> the map onto legacy items). The FE degrades to the full `romaji` line when a token map is absent.
>
> Implementation note: `type`/`skill`/`status` are **app-level `StrEnum` on plain `text` columns**
> (no Postgres `CREATE TYPE`), matching the existing `role`/`ui_lang` pattern — so §7's
> `exercise_type` enum-migration step is **not** used. `exercises` also carries a `fingerprint`
> column (content hash) for generation dedup ([`39`](39-content-generation-pipeline.md)).

### 4.3 `audio_assets` — shared TTS library

> **Table exists** (`migrations/versions/2026_06_04_1200_audio_assets.py`); **bank synthesis at
> generation time is deferred** — `GenerateParams.audio` defaults to `false` and the player uses
> on-demand `GET /lessons/tts` (cached Google TTS, same `ja-JP-Chirp3-HD-Kore` voice as kanji) until pre-generated
> clips are backfilled. When enabled, generation reuses the Google TTS provider + GCS cache pattern
> from [`31`](31-kanji-rich-review.md) §6. Deduped by content hash so a phrase used in many
> exercises is synthesized once.

```sql
CREATE TABLE audio_assets (
    id          uuid PRIMARY KEY,
    text        text NOT NULL,                     -- exact spoken JA
    text_hash   text NOT NULL,                     -- sha256(voice_id|model|speed|normalize(text))
    lang        text NOT NULL DEFAULT 'ja',
    voice_id    text NOT NULL,
    model_id    text NOT NULL,
    speed       numeric(3,2) NOT NULL DEFAULT 1.0,
    gcs_path    text NOT NULL,                      -- tts/{voice}/{hash}.mp3
    duration_ms integer,
    words       jsonb,                              -- optional word-by-word timings (nice-to-have)
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX uq_audio_assets_hash ON audio_assets (text_hash);
```

### 4.4 `generation_runs` — audit + params + incrementality

```sql
CREATE TABLE generation_runs (
    id            uuid PRIMARY KEY,
    chapter_id    uuid NOT NULL REFERENCES chapters(id) ON DELETE CASCADE,
    params        jsonb NOT NULL,    -- {counts_by_type, langs:["id"]|["id","en"], audio:true, level}
    status        text NOT NULL DEFAULT 'running',  -- running | done | failed
    requested_by  uuid REFERENCES users(id) ON DELETE SET NULL,
    model         text,
    totals        jsonb,             -- {created, updated, skipped, audio_synth, est_cost_usd}
    error         text,
    created_at    timestamptz NOT NULL DEFAULT now(),
    finished_at   timestamptz
);
CREATE INDEX ix_generation_runs_chapter ON generation_runs (chapter_id, created_at);
```

### 4.5 `exercise_attempts` — per-user runtime (one row per answer)

```sql
CREATE TABLE exercise_attempts (
    id           uuid PRIMARY KEY,
    user_id      uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    exercise_id  uuid NOT NULL REFERENCES exercises(id) ON DELETE CASCADE,
    lang         text NOT NULL DEFAULT 'id',
    answer       jsonb,                              -- what the learner submitted
    correct      boolean NOT NULL,
    elapsed_ms   integer,
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_attempts_user_time ON exercise_attempts (user_id, created_at DESC);
CREATE INDEX ix_attempts_exercise ON exercise_attempts (exercise_id);
```

Feeds XP/streak ([`33`](33-streak-and-activity.md)), future personalization, and **difficulty
calibration** (an item the cohort fails a lot is auto-flagged for review, [`41`](41-content-review-and-improvement.md) §4).

### 4.6 `exercise_feedback` — the improvement signal (per-user, **validated before it acts**)

A learner 👎/report is a **signal, not an edit**. It lands as `status='pending'` and **must be
validated by an admin** before it flags the item or enables an LLM "improve" — we never let one
user's tap auto-mutate shared content ([`41`](41-content-review-and-improvement.md) §1–§3).

```sql
CREATE TABLE exercise_feedback (
    id           uuid PRIMARY KEY,
    user_id      uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    exercise_id  uuid NOT NULL REFERENCES exercises(id) ON DELETE CASCADE,
    vote         text,                               -- 'up' | 'down' (the 👍/👎)
    reason       text,                               -- down only: wrong_answer | bad_audio | typo | unclear | other
    comment      text,
    lang         text NOT NULL DEFAULT 'id',
    -- validation gate (down-votes/reports only; 'up' is informational and auto-resolved):
    status       text NOT NULL DEFAULT 'pending',    -- pending | validated | rejected | resolved
    validated_by uuid REFERENCES users(id) ON DELETE SET NULL,
    validated_at timestamptz,
    resolution   text,                               -- admin note: why valid/invalid; links to revision
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX uq_feedback_user_exercise ON exercise_feedback (user_id, exercise_id);
CREATE INDEX ix_feedback_status ON exercise_feedback (status, created_at);
```

- `pending` → admin reviews in the validation queue. **`validated`** (the report is real) flags the
  exercise and **unlocks** manual edit / AI-improve for it; **`rejected`** (not an issue) closes it
  without touching content; **`resolved`** is set once a fix ships (linked to an `exercise_revisions`
  row). Cohort failure-rate auto-flags ([§4.5](#45-exercise_attempts--per-user-runtime-one-row-per-answer))
  still apply directly, but **user reports always pass through validation first**.

### 4.7 `exercise_explain_cache` — optional cached "ask why" (§5.4)

```sql
CREATE TABLE exercise_explain_cache (
    exercise_id  uuid NOT NULL REFERENCES exercises(id) ON DELETE CASCADE,
    lang         text NOT NULL,
    question_hash text NOT NULL,                     -- sha256(normalized follow-up question)
    body         text NOT NULL,
    body_romaji  text,
    created_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (exercise_id, lang, question_hash)
);
```

### 4.8 Per-user progress (stepwise parts + unlock gate)

A chapter is **not** served all at once: its active exercises are sliced into ordered **parts** of
`settings.lesson_part_size` (dev ≈3 / prod ≈7) that the learner clears one at a time (Duolingo-style
1/3 → 2/3 → 3/3). Parts are **deterministic and derived** (canonical order by `position`, then `id`;
`parts_total = ceil(active/size)`) — no parts table.

Durable progress lives in three layers:
- `exercise_attempts` — every answer (granular; feeds XP + future personalization).
- `study_sessions` (`kind='lesson'`, **new** `chapter_id` + `part_index`) — one row = one played
  part; the resumable, durable "did this lesson" history (reuses the kanji freeze, [`36`](36-kanji-card-delivery-and-scheduling.md)).
- **`lesson_progress`** (new table, per `(user_id, chapter_id, part_index)`, `uq` on all three) —
  the **authoritative unlock gate + achievement record**, written when a part's frozen set
  completes: `status` (`active`|`done`), `total`, `best_accuracy`, `perfect` (zero-mistake run),
  `stars` (0–3: 3=perfect, 2≥80%, 1=done), `attempts`, `completed_at`.

> Unlock is **part/chapter completion, never XP**: part *k* opens iff `k==0` or part `k-1` is done;
> chapter *N* opens iff it's first or chapter `N-1` is fully done. The chapter rollup (k/N,
> chapter-done) is **derived** from `lesson_progress` (no separate chapter table). Migrations:
> `0046_exercise_attempts`, `0047_exercise_feedback`, `0048_exercise_explain_cache`,
> `0049_lesson_progress`, `0050_study_session_lesson_cols`.

---

## 5. Cross-cutting rules

### 5.1 Bilingual generation rule
`langs` defaults to `["id"]`; when unset the generator produces **both `id` and `en`** (mirror —
same JA/structure, localized text only). Materials are ID-only, so `en` is an LLM mirror of `id`,
never a re-grounding. **Japanese + romaji are shared/language-independent;** everything else is
localized: explanations (`explanation_id`/`explanation_en`), sentence **meanings**
(`meaning_id`/`meaning_en` — the natural translation of `ja`, surfaced in the result banner for
fill_blank/mcq/speak/build/listen/transform), learner-facing **cues** (`prompt_id`/`prompt_en`,
`instruction_id`/`instruction_en`), and the **match_pairs left column** (`left_id`/`left_en` on
every pair). The delivery layer + UI pick the field matching the learner's `lang`. When `en` is
requested the completeness gate (`_missing_en`) drops any item still missing one of these EN
fields — including a pair without `left_en`, which otherwise renders as Indonesian to an EN learner.
Explanations must be **rich** (a taught 2–4 sentence note, not a one-line label) and must never
reveal the answer inside a cue/instruction.

### 5.2 Romaji is mandatory in every explanation
`explanation_romaji` (and any JA inside option glosses) is spaced + sentence-cased per
[`31`](31-kanji-rich-review.md) §7.5 — the client renders it verbatim. CI guard: an active exercise
whose explanation contains JA but has empty `explanation_romaji` fails validation
([`39`](39-content-generation-pipeline.md) §4).

### 5.3 Provenance is mandatory
Every generated exercise carries `source_id` + `evidence_chunk_ids` (the `chunks` rows it was
grounded on) so the reader can jump to the passage and reviewers can verify it. The generator must
ground in chapter material (ADR-013/014) — no free invention.

### 5.4 Edited-protection (manual wins)
`edited=true` marks an item a human corrected; regeneration/AI-improvement **adds new items or
updates only `edited=false` ones**, never clobbering a human fix — same rule as
`kanji.mnemonic_edited` (root CLAUDE.md). Versioned via `version` + a row in
[`41`](41-content-review-and-improvement.md)'s history.

---

## 6. ORM / DTO placement (rule 9)

- ORM (one model per domain file): `app/models/learning.py` (Chapter, Exercise, AudioAsset,
  GenerationRun, ExerciseAttempt, ExerciseFeedback). Attempts/feedback may split if the file grows.
- DTOs: `app/schemas/exercise.py` (the discriminated `ExerciseContent` union + `ExerciseOut` that
  **omits `grading`**), `app/schemas/lesson.py` (path/session DTOs, [`42`](42-lessons-delivery-api.md)),
  `app/schemas/generation.py` ([`39`](39-content-generation-pipeline.md)).
- Repos: `app/repositories/learning_repo.py` (bank reads/writes), `audio_repo` (asset cache).
- `ExerciseOut` NEVER serializes `grading` or `evidence_chunk_ids` (reviewer-only) to learners.

---

## 7. Migration from the legacy drill model

The legacy `exercises` (exam-seed extracts), `drill_sets`, `drill_items`, and the `drill_type`
enum are **dropped** (they were lightly used and are superseded by this bank). Migration order (timestamped files under `migrations/versions/`, one table each):

| File | Table / change |
|------|----------------|
| `2026_06_04_1100_chapters.py` | `chapters` |
| `2026_06_04_1110_generation_runs.py` | `generation_runs` |
| `2026_06_04_1120_exercises.py` | `exercises` (+ `exercise_type` enum) |
| `2026_06_04_1130_exercise_revisions.py` | `exercise_revisions` |
| `2026_06_04_1200_audio_assets.py` | `audio_assets` |
| `2026_06_04_1210_exercise_attempts.py` | `exercise_attempts` |
| `2026_06_04_1220_exercise_feedback.py` | `exercise_feedback` |
| `2026_06_04_1230_exercise_explain_cache.py` | `exercise_explain_cache` |
| `2026_06_04_1240_lesson_progress.py` | `lesson_progress` |
| `2026_06_04_1250_study_session_lesson_cols.py` | `study_sessions` lesson columns |
| `2026_06_06_1000_users_preferences.py` | `users.preferences` (cross-device learner prefs) |

Legacy `drill_sets` / `drill_items` / `drill_type` retirement remains a follow-up migration.

the legacy REST spec (`13-rest-tutor-grammar.md`, removed): `/grammar/drills*` handlers are gone; `/tutor/ask`
stays. The frontend grammar-drills page (`15-feature-grammar-drills.md`, removed)
is folded into the lesson player ([FE 32](../../frontend/docs/32-feature-lesson-player.md)).

---

## 8. Acceptance criteria

- A chapter row exists per Bab with a stable `order_index`; the path lists chapters in order
  without exposing `level`. (`test_chapters_order_no_level_leak`)
- An exercise round-trips: generated → stored with `content`+`grading`+bilingual explanation+romaji
  → served as `ExerciseOut` **without** `grading`/evidence. (`test_exercise_out_hides_grading`)
- Audio assets dedupe by `text_hash` (one synth per unique phrase). (`test_audio_asset_dedupe`)
- A manual edit sets `edited=true`; a later regeneration does not overwrite it. (`test_edited_protection`)
- An active exercise with JA in its explanation but empty romaji fails validation. (`test_romaji_required`)
- `ExerciseOut` for `mcq` never leaks the correct index. (`test_mcq_answer_not_leaked`)

---

> Next: generation pipeline [`39`](39-content-generation-pipeline.md) · merge-back
> [`40`](40-content-merge-back-and-chapter-read.md) · review/improvement
> [`41`](41-content-review-and-improvement.md) · delivery [`42`](42-lessons-delivery-api.md) ·
> contract [`10`](10-api-contract.md) · FE path [`31`](../../frontend/docs/31-feature-lessons-path.md)
> + player [`32`](../../frontend/docs/32-feature-lesson-player.md).

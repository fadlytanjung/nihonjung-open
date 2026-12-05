# backend/42 — Lessons delivery API

> **Status: implemented (2026-06).** Serving the **learning path** (chapters) and
> **running a lesson** from the pre-generated bank ([`38`](38-learning-content-model.md)) — all
> **DB reads + DB/STT grading**, **no LLM on the answer path** (the cost guarantee). Personalization
> (which items, in what order, spaced) is **deferred**; this doc defines the stable serving contract
> with a clear seam for it later.

---

## 1. Surfaces

| Route | Purpose | Metered |
|-------|---------|---------|
| `GET /lessons/path` | the chapter path + per-user progress (path screen, [FE 31](../../frontend/docs/31-feature-lessons-path.md)) | no |
| `GET /lessons/chapters/{id}` | start/continue a lesson session for a chapter → exercises (no answers) | no |
| `POST /lessons/exercises/{id}/answer` | submit an answer → graded result + stored explanation | no |
| `POST /lessons/exercises/{id}/explain` | "ask why" follow-up (stored, optional **cached** LLM) | tokens (only on cache miss) |
| `POST /lessons/exercises/{id}/feedback` | 👍/👎 report → **queued `pending`**, validated before it acts ([`41`](41-content-review-and-improvement.md)) | no |
| `GET /lessons/audio/{asset_id}` | stream/redirect a cached TTS clip | no |
| `GET /lessons/tts?text=` | on-demand TTS for a JA phrase (fixed **`ja-JP-Chirp3-HD-Kore`** voice — Google TTS, ADR-019 — cached by hash) — powers the 🔊 left of a sentence; response includes **`X-Cache-Hit: 0|1`** | audio (cache hit → free) |

All learner-facing reads return `ExerciseOut` — **`grading`, `evidence_chunk_ids`, and `source_id`
internals are omitted** ([`38`](38-learning-content-model.md) §6).

---

## 2. Path screen

```jsonc
// GET /lessons/path?lang=id
{ "chapters": [
  { "chapter_id":"uuid", "chapter_no":1, "title_id":"Bab 1 — Salam", "order_index":1,
    "total":18, "completed":18, "parts_total":3, "completed_parts":3, "state":"done",  "xp":120 },
  { "chapter_id":"uuid", "chapter_no":2, "title_id":"Bab 2 — Ini apa?", "order_index":2,
    "total":22, "completed":7,  "parts_total":4, "completed_parts":1, "state":"active","xp":40 },
  { "chapter_id":"uuid", "chapter_no":3, "title_id":"Bab 3", "order_index":3,
    "total":0,  "completed":0,  "parts_total":0, "completed_parts":0, "state":"locked" }  // no exercises yet
] }
```

- **No `level`/JLPT in the payload** — the path is chapter-only ([[no-jlpt-level-in-ui]]).
- A chapter is split into `parts_total = ceil(active / lesson_part_size)` ordered parts the learner
  clears one at a time; `completed_parts` drives the k/N node display ([`38`](38-learning-content-model.md) §4.8).
- `state`: `done | active | locked`. **Only `published` chapters** appear on the path (draft chapters
  are admin-only). **Unlock = part/chapter completion, not XP** (read from `lesson_progress`):
  `active` iff first published chapter **or** previous chapter fully done; `locked` otherwise.
- `xp` is **display-only** (derived `completed * 10`); it never gates. The path mirrors the
  Duolingo node screen (IMG_2798 / Screenshot 2.24.06).

---

## 3. Running a lesson (frozen session)

```jsonc
// GET /lessons/chapters/{chapter_id}?lang=id&part=0          // part optional, 0-based → current part if omitted
{ "session": { "id":"uuid", "chapter_id":"uuid", "part_index":0, "parts_total":4,
               "completed":0, "total":7 },
  "exercises": [ ExerciseOut, ... ] }    // ONE PART (≤ lesson_part_size); content WITHOUT answers
```

- A **lesson session serves one chapter PART** (not the whole chapter): the part's exercise ids are
  frozen into `study_sessions` (`kind='lesson'`, `chapter_id`, `part_index`), so reloads resume the
  same part (same freeze mechanism as kanji [`36`](36-kanji-card-delivery-and-scheduling.md) §3.3).
  `part` defaults to the **current** (first not-done) part; an explicit later part is **403** until
  the previous part is done (the unlock gate is enforced server-side, not just hidden in the UI).
- **Selection is deterministic for v1** (coverage-first by `position`). The personalization seam is
  the same ranker hook used for kanji ([`32`](32-kanji-due-personalization.md)) — added later
  without changing this contract.

---

## 4. Answering (DB/STT grading — the cost guarantee)

```jsonc
// POST /lessons/exercises/{exercise_id}/answer
// req  (type-specific answer shapes below)
{ "session_id":"uuid", "answer": <type-specific>, "lang":"id", "elapsed_ms": 4200,
  "spoken_text": null }                                  // speak_repeat uses the STT transcript
// 200
{ "correct": true,
  "expected": <revealed answer/order/pairs + ja>,        // revealed AFTER answering
  "explanation_id":"…", "explanation_en":"…", "explanation_romaji":"…",
  "meaning_id":"…", "meaning_en":"…",                   // natural translation for the result banner
  "ja":"…", "romaji":"…",                               // full JA sentence (banner)
  "source": { "source_id":"uuid", "file_name":"…", "page":17 },   // chip → reader
  "xp": 12, "combo": 3,                                  // xp derived (display); combo = run streak
  "part_done": true, "perfect": true, "stars": 3,        // set when the PART completes
  "chapter_done": false, "unlocked_next": true }         // last part → chapter done / next opens
```

Answer shapes + grading by type (server, **no LLM** — `normalize_reading` from `app/utils/japanese.py`):

| type | submit | grade |
|------|--------|-------|
| `mcq` | `{index}` (or `{option_id}`) | chosen index == `grading.answer` (int; str label tolerated) |
| `fill_blank` / `transform` / `translate_word` | `{text}` | `normalize(text)` ∈ `grading.answer_set` (kana/long-vowel tolerant) |
| `build_sentence` / `listen_choose` | `{order:[idx…]}` | order ∈ accepted (`grading.order` / `orders`); token-string order tolerated |
| `match_pairs` | `{pairs:{left:ja}}` | every left maps to its own `ja` (identity map from `content.pairs`) |
| `speak_repeat` | `{spoken_text}` (or `spoken_text` field) | STT transcript → kana-normalize vs `grading.expected`/`answer_set` |

On a part-completing answer the server upserts `lesson_progress` (best accuracy / perfect / stars),
marks the `study_sessions` row done, and fires the daily 🔥 (`source="lesson"`, [`33`](33-streak-and-activity.md)).

- Writes one `exercise_attempt` (idempotent per `(session, exercise)` re-answer rules TBD), updates
  progress + XP/streak ([`33`](33-streak-and-activity.md)).
- The **explanation is read from the row** ([`38`](38-learning-content-model.md)) — no generation.
  Romaji is always present (§5.2 of [`38`](38-learning-content-model.md)).

---

## 5. "Ask why" follow-up (DB-first + cached LLM)

```jsonc
// POST /lessons/exercises/{exercise_id}/explain
{ "question": "Kenapa pakai の di sini?", "lang":"id" }
// 200 → { "body":"…","body_romaji":"…","cached": true|false }
```

- Hashes the normalized question → look up `exercise_explain_cache`
  ([`38`](38-learning-content-model.md) §4.7). **Hit ⇒ return stored** (free). **Miss ⇒ one** grounded
  LLM call (on the exercise's `evidence_chunk_ids` + merge-back of its page), store, return. So the
  worst case is one token spend per unique question per item, ever — the Duolingo "Explain My Answer"
  affordance (IMG_2805) without paying on every open.
- LLM on cache miss is implemented; **quota metering for `explain` is NOT wired yet** (no
  `usage_events` row on miss — follow-up). Romaji regenerated server-side.

---

## 6. Acceptance criteria

- `GET /lessons/path` lists chapters in `order_index` with derived progress and **no level/JLPT
  field**. (`test_path_progress_no_level`)
- A lesson session freezes a slice and resumes on reload. (`test_lesson_session_resume`)
- Each type grades correctly from DB/STT with **zero LLM calls**; explanation comes from the row.
  (`test_answer_grading_no_llm`)
- `ExerciseOut` and the answer response never leak `grading`/evidence before answering.
  (`test_no_answer_leak`)
- `explain` returns cached on the second identical question (one LLM call total). (`test_explain_cache`)
- `feedback` 👎 records as **pending** and returns `{status:"pending"}` — it does **not** flag/change
  content until an admin validates it ([`41`](41-content-review-and-improvement.md)). (`test_feedback_pending`)

---

## 7. Open questions
- Re-answer / retry policy within a session (Duolingo re-queues missed items at the end).
- Hearts/energy gating vs our genki/quota model ([`12`](12-security-and-quota.md)).
- Personalization ranker inputs (attempts + SRS overlap) — deferred ([`32`](32-kanji-due-personalization.md)).

> Related: model [`38`](38-learning-content-model.md) · contract [`10`](10-api-contract.md) ·
> streak/XP [`33`](33-streak-and-activity.md) · FE path [`31`](../../frontend/docs/31-feature-lessons-path.md)
> + player [`32`](../../frontend/docs/32-feature-lesson-player.md).

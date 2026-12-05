# Plan 005 — Exam practice

## Slice 1 — Access (AC-005-1…3)
| # | Change | File(s) |
|---|---|---|
| 1 | `quotas.exam_access` bool, server default false; deferred column read through a repo that answers false if the column is missing (same pattern as 004c) | `migrations/versions/2026_11_30_1000_quotas_exam_access.py`, `app/models/user.py`, `app/repositories/exam_access_repo.py` |
| 2 | `/me.exam_access` (admins true) | `app/schemas/user.py`, `app/services/auth_service.py` |
| 3 | `require_exam_access` dependency | `app/core/security.py` |
| 4 | Admin list + patch; page "Exam access" | `app/routers/admin.py`, `app/services/admin_service.py`, `frontend/src/features/admin/ExamAccessPage.tsx` |

## Slice 2 — Bank (AC-005-4)
| # | Change | File(s) |
|---|---|---|
| 1 | Curated set A seed (67 items, explanations in Indonesian) | `app/data/exam/n5_set_a.json` |
| 2 | Pure distractor rules (kana perturbation, look-alike kanji map), tested | `app/services/exam_rules.py` |
| 3 | Bank builder: curated + derived from `vocab` of N5 sources + mapped `exercises` (`mcq`/`fill_blank` grammar, `build_sentence`) of published N5 chapters; dedupe by item id | `app/services/exam_bank.py` (pure), `app/services/exam_bank_service.py`, `app/repositories/exam_repo.py` |
| 4 | Choukai TTS per script line (female/male voice from config) via `GoogleTts.synthesize(gcs_key=…)` with a stable key `exam/<set>/<item>/<line>.mp3`; route streams the clip, metered like lesson audio; warm-up script | `app/services/exam_audio.py`, `app/routers/exam.py`, `scripts/exam_synth_audio.py` |

## Slice 3 — Sessions, grading, prediction (AC-005-5…12)
| # | Change | File(s) |
|---|---|---|
| 1 | Tables `exam_sessions`, `exam_answers` (one migration each) | `migrations/versions/2026_11_30_1001_exam_sessions.py` (0063), `…_1002_exam_answers.py` (0064), `app/models/exam.py` |
| 2 | Pure scoring + prediction: weighted accuracy per mondai → section scores; recency/mode-weighted estimate; 80 % range from a binomial standard error; pass likelihood by normal approximation over all three rules | `app/services/exam_scoring.py`, `app/services/exam_prediction.py` |
| 3 | Routes: `GET /exam/sessions` (history), `POST /exam/sessions`, `GET /exam/sessions/{id}`, `GET /exam/sessions/{id}/items/{i}/audio/{line}`, `PUT /exam/sessions/{id}/answers`, `POST /exam/sessions/{id}/sections/{n}/close`, `POST /exam/sessions/{id}/submit`, `GET /exam/prediction`, `GET /exam/review` | `app/routers/exam.py`, `app/services/exam_service.py`, `app/schemas/exam.py` |

## Slice 4 — Client (AC-005-4…13)
| # | Change | File(s) |
|---|---|---|
| 1 | Wire types + API | `frontend/src/entities/exam/{types,api}.ts` |
| 2 | Pages: home (prediction, history, modes), exam runner (timer, mark sheet, audio once), results, review; port of the prototype's look into the design system | `frontend/src/features/exam/*` |
| 3 | Route `/exam` behind `exam_access`; nav entry only when enabled | `frontend/src/app/router.tsx`, `guards.tsx`, nav |

## Slice 5 — Readable review (AC-005-14…16)
| # | Change | File(s) |
|---|---|---|
| 1 | Pure kana ↔ romaji (wapuro Hepburn: `ou`, `ii`; particles は/へ/を as wa/e/o when marked) | `app/utils/kana.py` |
| 2 | Readings as markup: `{漢字|かんじ}` puts a reading over a kanji run; `[[…]]` keeps its underline. A text's reading is `{ruby, romaji}`. Built by code for derived items: vocab items from the row's own `reading`; exercise items from `tokens` + `token_romaji` (romaji → kana, then the kana parts of each token anchor the reading of its kanji runs, は/を/へ accepted as わ/お/え). Curated set A stores its readings and English explanations in the seed | `app/services/exam_reading.py`, `app/services/exam_bank.py`, `app/data/exam/n5_set_a.json` |
| 3 | `ExamItem.explanation_en`, `ExamItem.reading`; `ItemFeedback`, `ItemResult`, `ReviewItem` carry `explanation_en` and `reading`; `ItemOut` never carries `reading`. Stored session copies are completed from the bank by id when their texts match | `app/schemas/exam.py`, `app/services/exam_service.py` |
| 4 | Client: markup → `<ruby>` with a romaji line; explanation by app language; walkthrough, practice feedback and review list show every choice with readings | `frontend/src/features/exam/*`, `frontend/src/entities/exam/types.ts` |

No morphological analyser at runtime: fugashi + unidic-lite was measured on 2026-12-01 (+8 MiB
resident, 248 MiB dictionary on disk) and reads 火曜日 as かようひ, which is one of that item's
distractors. It was used once, in an isolated environment and not as a project dependency, to
draft the curated readings; every draft line was then checked by hand.

## Slice 6 — Translations in the review (AC-005-17, 18)
| # | Change | File(s) |
|---|---|---|
| 1 | `JaText.meaning_id`, `JaText.meaning_en`: the translation, line for line with `ruby` (a passage keeps its line breaks; an empty line stays empty) | `app/schemas/exam.py` |
| 2 | Vocab items: the target and the key carry the row's `gloss_id`/`gloss_en`. Bank grammar items: the complete sentence carries `content.meaning_id`/`meaning_en`, and the explanation no longer repeats that meaning | `app/services/exam_bank.py` |
| 3 | Curated set A: translations in both languages written into the seed during authoring (not generated at runtime); the owner reads them in the manual test | `app/data/exam/n5_set_a.json` |
| 4 | `complete_from_bank` takes the bank's reading and explanations whenever the shown text matches, not only when the stored copy has none | `app/services/exam_bank.py` |
| 5 | Client: the translation line by app language under the romaji line; multi-line texts render line by line (Japanese, romaji, translation) | `frontend/src/features/exam/Ruby.tsx`, `model/view.ts` |

## Slice 7 — Choice notes for kanji and particle questions (AC-005-19, 20)
| # | Change | File(s) |
|---|---|---|
| 1 | Slip kind of a wrong reading (the rule that made it) | `app/services/exam_rules.py` |
| 2 | Choice notes, pure: slip, another word's reading, look-alike kanji, glossary entry; applied to options without a note at bank build | `app/services/exam_notes.py`, `app/services/exam_bank.py` |
| 3 | Kanji readings and meanings for the look-alike characters, one reading per kind and the kanji's own meaning (the kanji table's glosses are sometimes from a compound) | `app/data/exam/look_alike_kanji.json`, `app/services/exam_bank_service.py` |
| 4 | Glossary of particles and grammar forms in both languages (kanji entries carry a reading) | `app/data/exam/choice_glossary.json` |
| 5 | `ExamItem.previous_prompts` for corrected curated items; `complete_from_bank` accepts them | `app/schemas/exam.py`, `app/services/exam_bank.py`, `n5_set_a.json` |
| 6 | Client: notes may carry `{漢字|かな}` markup | `frontend/src/features/exam/Ruby.tsx` |

## Contract and data changes
- `backend/docs/10`: `/me.exam_access`; §Exam endpoints above; admin `GET/PATCH /admin/exam-access`.
- `backend/docs/05` §7b: `exam_sessions(id, user_id, mode, scope, set_version, items jsonb, sections jsonb, shortfall jsonb, status, scores jsonb, created_at, submitted_at)`, `exam_answers(id, session_id, user_id, item_index, item_id, mondai, mode, choice, correct, answered_at)`.
- Three migrations (after `0061`); **applied to production only by the owner** as a deploy step. Code tolerates the missing column before migration.

## Scoring model (code, not a model)
- Section weights per mondai approximate the published N5 point distribution: 言語知識・読解 120 = 文字語彙 ≈ 40 %, 文法 ≈ 30 %, 読解 ≈ 30 %; 聴解 60 split evenly by item.
- Prediction = weighted accuracy per scoring group over the last 200 answers (simulation ×2, half-life 3 days), mapped through the same weights; range = ±1.28·SE with SE from p̃(1−p̃)/n_eff (Laplace-smoothed, effective sample size); pass likelihood = P(lk ≥ 38) · P(li ≥ 19) · P(total ≥ 80), normal approximations with a half-point continuity correction, multiplied as if independent (cautious). 言語知識・読解 needs every group answered.
- Labelled an estimate. JLPT scaled scoring is not public; we do not claim equivalence.

## Dependencies
None new.

## Branch
`feat/005-exam-practice` is stacked on `feat/004c-tutor-live-engine`: `main` has none of the
SDD docs, the Google TTS provider or the 004c access pattern this spec reuses.

## Constitution check
| Principle | ✔ / note |
|---|---|
| P2 numbers from code | Grading, scores and prediction are pure tested functions |
| P10 quotas | Only TTS for curated scripts, run once offline by a script; no per-request model call |
| P11 tenant isolation | Sessions/answers filtered by `user_id`; bank reads only shared content |
| P12 | Exception above, gated by `exam_access` |

## Risks
1. Production data volume in N5 vocab/exercises is unknown from here; curated set A guarantees a full simulation regardless.
2. Timeline: usable build targeted for Wed 2 Dec so Thu–Sat are practice days; deploy needs the owner's go.

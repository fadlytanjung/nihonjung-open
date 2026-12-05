# Tasks 005 — Exam practice

## Slice 1 — Access
- [x] **T005-01** **TDD** `exam_access` rules (admin always true; missing column → false): `tests/exam/test_exam_access.py`, then `app/services/exam_access.py`, `app/repositories/exam_access_repo.py`, deferred model column. (AC-005-2)
- [x] **T005-02** Migration `quotas.exam_access` (`0062`, applied up/down/up on the local DB); model column deferred; schema doc. (AC-005-3)
- [x] **T005-03** **TDD** `/exam/*` → 403 `exam_not_enabled` for a learner without access: `tests/exam/test_exam_access_api.py`, then `app/services/exam_gate.py` + router-level `require_exam_access` in `app/routers/exam.py` (T005-13 asserts it on every route). (AC-005-1)
- [x] **T005-04** `/me.exam_access`; admin `GET/PATCH /admin/exam-access`; contract doc §8c (whole exam API): `tests/exam/test_exam_admin_api.py`. (AC-005-2, 3)
- [x] **T005-05** Admin page "Akses Ujian" (`features/admin/ExamAccessPage.tsx`) + admin nav + route; `MeResponse.exam_access`. (AC-005-3)

## Slice 2 — Bank
- [x] **T005-06** Curated set A seed JSON (`app/data/exam/n5_set_a.json`, 67 items; the 情報検索 table is structured data, not HTML) + N5 layout (`services/exam_layout.py`) + item schema (`schemas/exam.py`) + validation test `tests/exam/test_exam_seed.py`. (AC-005-4)
- [x] **T005-07** **TDD** distractor rules: `tests/exam/test_exam_rules.py` (never equals answer, unique, kana-only, other valid spellings/readings excluded; slips first, other words' readings fill the gap), then `app/services/exam_rules.py`. (AC-005-4)
- [x] **T005-08** **TDD** bank builder with fixtures (curated + derived + mapped exercises, mondai counts, groups kept whole, shortfall report, answer never in payload, a build whose key does not spell its `translation_id` is dropped): `tests/exam/test_exam_bank.py`, then `services/exam_bank.py` (pure), `services/exam_bank_service.py`, `repositories/exam_repo.py`. Local data: moji_1 636, moji_2 112, bunpou_1 117, bunpou_2 96 items. (AC-005-4)
- [x] **T005-09** Choukai audio: `services/exam_audio.py` (one clip per line, narrator/female/male voice from config, stable GCS key with a hash of voice+words), `GoogleTts.synthesize(voice=…)`, warm-up `scripts/exam_synth_audio.py` (24 items, 123 lines, 2,522 characters); transcript ships in the item payload for the client fallback: `tests/exam/test_exam_audio.py`. (AC-005-6)

## Slice 3 — Sessions, grading, prediction
- [x] **T005-10** Migrations `exam_sessions` (0063), `exam_answers` (0064), applied up/down/up locally; models `app/models/exam.py`; schema doc §7b.
- [x] **T005-11** **TDD** scoring: `tests/exam/test_exam_scoring.py` (section scores, group weights, pass marks at/below/above 38/19/80, a section below its minimum fails, scaling on items served, per-mondai breakdown, weakest three, order independence, monotonic), then `services/exam_scoring.py`. (AC-005-7, 8)
- [x] **T005-12** **TDD** prediction: `tests/exam/test_exam_prediction.py` (weights, 14/15/16 boundary, every group needed, ranges inside bounds and narrowing with data, recency, simulation weight, latest 200 only), then `services/exam_prediction.py` (split from `exam_scoring.py`). (AC-005-10, 11)
- [x] **T005-13** **TDD** session API: `tests/exam/test_exam_api.py` (every route gated, layout without keys, resume, deadline + 29/30/31 s, closing the last section submits, blanks wrong, practice feedback, review add/remove, prediction, history, foreign session 404, metered line audio), then `services/exam_session_rules.py` (pure timing), `services/exam_service.py`, `ExamSessionRepo`, `routers/exam.py`. Real-DB smoke run against local Postgres (rolled back). Practice grades only answered items; a simulation writes blanks at submit. (AC-005-1, 4, 5, 6, 7, 9, 10, 13)

## Slice 4 — Client
- [x] **T005-14** Entities `exam`: wire types (`types.ts`, mirrors §8c), `api.ts` (incl. section open), query hooks (`hooks.ts`).
- [x] **T005-15** Exam home `features/exam/ExamHomePage.tsx` (route `/exam`): prediction card labelled "Perkiraan, bukan skor resmi" with range bars and pass marks, mock exam start/resume, practice by section or mondai, review count, history; exam strings in `shared/i18n` (id+en); pure view logic `model/view.ts` + `view.test.ts`. (AC-005-10, 12)
- [x] **T005-16** Runner `ExamRunnerPage.tsx` (route `/exam/run/:id`, full-screen): section timer from the server clock offset, auto-close at zero, end-part confirm, break screen before the next part, mark sheet, resume at the first blank; `ExamItemCard.tsx` (passage, table, ★ build, underlines, audio-only options); `useChoukaiAudio.ts` (lines in order, once per mock exam, transcript on failure). (AC-005-5, 6)
- [x] **T005-17** Practice mode: `FeedbackPanel.tsx` right after each answer (right or not, the key by number and text, the Indonesian explanation; audio-only choices revealed), the first answer stands, audio replay, finish → results. (AC-005-13)
- [x] **T005-18** Results (`ExamResults.tsx`: pass banner, section scores against pass marks, right count, weakest three as one-tap practice, per-mondai bars, walkthrough with transcript and explanation) + review page (`ExamReviewPage.tsx`, route `/exam/review`: key, last choice, explanation, practice them). (AC-005-7, 8, 9)
- [x] **T005-19** `RequireExamAccess` guard on `/exam`, `/exam/review`, `/exam/run/:id` (no access → home) + the exam tab only with `/me.exam_access`: `frontend/src/app/examAccess.test.tsx`. (AC-005-1)

## Slice 5 — Readable review (owner request 2026-12-01)
- [x] **T005-20** **TDD** kana ↔ romaji: `tests/utils/test_kana.py` (table cases, っ, ん before vowels, long vowels, particles, round trip), then `app/utils/kana.py`. (AC-005-15)
- [x] **T005-21** **TDD** readings for derived items: `tests/exam/test_exam_reading.py` (markup parse, kanji-run alignment incl. は/を/へ, every kanji covered, vocab and exercise items, 表記 distractors without a reading, options keep their reading through the shuffle), then `services/exam_reading.py`, `ExamItem.explanation_en` + `reading`, vocab/exercise items in both languages. (AC-005-14, 15)
- [x] **T005-22** Curated set A: English explanations and readings for all 67 items (drafted with fugashi in an isolated environment, checked by hand); seed test: both languages present, every kanji has a reading, the plain text of each reading equals the text shown. (AC-005-14, 15)
- [x] **T005-23** **TDD** API: feedback, results and review carry `explanation_en` + `reading`; an unanswered item carries none; a session stored without them is completed from the bank when id and text match (`tests/exam/test_exam_api.py`); contract §8c. (AC-005-14, 15, 16)
- [x] **T005-24** Client: ruby markup renderer + romaji line (`model/view.ts` + tests), explanation by app language, results walkthrough, practice feedback and review list with every choice and the complete sentence. (AC-005-14, 15)

## Slice 6 — Translations in the review (owner request 2026-12-02)
- [x] **T005-26** **TDD** `JaText.meaning_id`/`meaning_en` (line count equals `ruby`'s); vocab target and key carry the row's gloss; a bank grammar sentence carries the exercise's meaning and the explanation drops its "Arti/Meaning" line; a stored copy takes the bank's current reading whenever its text matches (`tests/exam/test_exam_reading.py`, `test_exam_api.py`); contract §8c. (AC-005-17, 18)
- [x] **T005-27** Curated set A: Indonesian and English translations for every question sentence, complete sentence, passage line, question line, transcript line and word/sentence choice; seed test: both languages present where required, line counts match, passage blanks kept. (AC-005-17)
- [x] **T005-28** Client: translation line by app language under the romaji line, multi-line texts line by line (`model/view.ts` + tests, `ItemReview.test.tsx`). (AC-005-17)
- [x] **T005-29** Slice 6 close: `make check` green; status doc; manual test steps.

## Slice 7 — Choice notes (owner request 2026-12-03)
- [x] **T005-30** **TDD** slip kinds (`tests/exam/test_exam_rules.py`) and choice notes for 漢字読み and 表記: misreading kind, another word's reading, look-alike kanji from the kanji table (replaced by T005-34), curated notes kept (`tests/exam/test_exam_notes.py`); bank build applies them; kanji info read with the bank. (AC-005-19)
- [x] **T005-31** Glossary of particles and grammar forms (`app/data/exam/choice_glossary.json`): every bank and curated choice of 文法 もんだい1 and 文章の文法; test: both languages, kanji entries read, every curated choice covered. (AC-005-19)
- [x] **T005-32** **TDD** `previous_prompts`: a stored copy of `a-bunpou_1-04` with its old prompt takes the bank's readings (`tests/exam/test_exam_api.py`). (AC-005-20)
- [x] **T005-33** Client: a note renders its readings (`Ruby.tsx`, `ItemReview.test.tsx`). (AC-005-19)
- [x] **T005-34** **TDD** Look-alike kanji list (`app/data/exam/look_alike_kanji.json`) in place of the kanji table for look-alike notes: every look-alike character and every kanji of a curated 表記 choice, one reading per kind, meaning in both languages (`tests/exam/test_exam_seed.py`). (AC-005-19)
- [x] **T005-35** Slice 7 close: `make check` green; status doc; manual test steps.

## Close
- [x] **T005-99** `make check` green; `docs/20-implementation-status.md`, `docs/specs/README.md`, `frontend/docs/08` routes; deploy + manual test guide `manual-test.md` (production at 0061 and its bank checked read-only).
- [x] **T005-25** Slice 5 close: `make check` green; status doc; manual test steps for the review.

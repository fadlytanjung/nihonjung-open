# 20 — Implementation status

> What is actually built. Updated in the **same commit** as any change that adds, completes or
> removes a component. Statuses: **Specified** → **In progress** → **Built** (tests green, suite
> named) → **Deployed** · **Partial** (built without a test that would catch a regression) ·
> **Cut** (deliberately dropped, with reason).

_Last updated: 2026-12-03 — branch `feat/005-exam-practice` (specs 001, 002, 003, 004c and 005)
deployed to production: api revision `nihonjung-api-00035-kmc`, the PWA on Firebase Hosting, the
database at migration `0064`. Not merged to `main`. The two 2026-12-02 deploys added spec 005's
readable review (US-005-6) and its translations (US-005-7); the 2026-12-03 deploy added its choice
notes (US-005-8). No migration in any of them._

"Built" below means a named gated suite covers the component's behaviour. Most of the product
predates acceptance-criterion test names, so several components that work in production are
**Partial** here: the word describes the tests, not the feature.

## Components

| Component | Spec / design | Status | Notes (tests, deviations) |
|---|---|---|---|
| anycrew method: agents, skills, rules, constitution, specs, status | this folder | Built | `.anycrew/`, `.claude/`, `.agents/`; `make check` |
| Auth, allowlist, sessions | `backend/docs/11` | Deployed | `tests/auth` (31) |
| Quota and usage ledger | `backend/docs/12` | Deployed | covered inside `tests/auth`, `tests/admin`; no boundary tests at/below/above limits |
| Ingestion (parse → IR → chunks) | `backend/docs/18–20` | Deployed · Partial | `tests/content` (89) cover pipeline units; parsers and embeddings are live-only |
| Vector store (pgvector, ADR-018) | `backend/docs/09` | Deployed · Partial | `tests/services/test_vector_repo_pg.py` is opt-in (needs Postgres) |
| Lessons F15 (generation, merge-back, delivery, grading) | `backend/docs/38–42` | Deployed · Partial | `tests/lessons` (23), `tests/content`; generation quality has no eval |
| Kanji SRS (FSRS, due deck, recall check) | `backend/docs/24`, `31`, `32`, `36` | Deployed · Partial | `tests/srs` (11); smart order (LLM rank) untested |
| **Kanji explain** | [spec 001](specs/001-kanji-card-reliability/spec.md) | **Deployed** 2026-12-01 (from branch) | `tests/kanji/test_explain_rules.py`, `test_explain_service.py`, `tests/utils/test_lang_detect.py`; eval `evals/test_kanji_explain.py` (16/16 on all deterministic metrics, 2026-11-15) |
| **Kanji reading audio** (study sheet + `/speak`) | [spec 001](specs/001-kanji-card-reliability/spec.md) | **Deployed** 2026-12-01 (from branch) | `frontend/src/features/kanji/lib/clipPlayer.test.ts`, `tests/kanji/test_speak_text.py`, `tests/services/test_google_tts.py`. Clip quality itself is unmeasured (docs/15 §4.5) |
| **Typing candidate bar** (katakana + kanji in lesson answer fields) | [spec 003](specs/003-ime-candidate-bar/spec.md) | **Deployed** 2026-12-01 (from branch) | `tests/lessons/test_ime_service.py`, `test_ime_route.py`; `frontend/src/shared/lib/ime.test.ts`, `features/lessons/player/KanaField.test.tsx`, `features/kanji/components/KanaInput.test.tsx` (rendered, jsdom). Also on the kanji recall card; seen working there in Chrome at phone size against the dev app (2026-11-15). Not yet tried with a real phone keyboard |
| Kanji stroke catalog | `backend/docs/45` | Deployed | `tests/kanji` stroke/KanjiVG/KANJIDIC suites |
| Kanji enrichment | `backend/docs/37` | Deployed · Partial | no tests; 236 of 1,067 kanji rows have no readings (local copy, 2026-11-15) |
| **Translator F14 — interpretation step** | [spec 002](specs/002-translator-eval-and-guard/spec.md), `backend/docs/34` | **Deployed** 2026-12-01 (from branch) | `tests/translator/test_translator_rules.py`, `test_translator_service.py::test_ac002_*`; eval `evals/test_translator.py` (22/22 on all metrics, 2026-11-15) |
| Translator F14 — WebSocket, STT, TTS, history | `backend/docs/17`, `34` | Deployed · Partial | `tests/translator`, `tests/stt` (10); the client hook has no test; audio quality unmeasured |
| AI Tutor F1 — classic engine (tap-to-talk) | `backend/docs/47`, `48` | Deployed · Partial | `tests/tutor`; no eval (spec 004a approved, not built) |
| **AI Tutor — live engine** (open mic, interruptible, opt-in per user) | [spec 004c](specs/004c-tutor-live-engine/spec.md), [design](specs/004-tutor-duplex-voice/design-option-b.md), ADR-020 | **Deployed** 2026-12-01 (from branch), switched off | `tests/tutor/test_tutor_live_service.py` (13), `test_tutor_instruction.py`, `test_tutor_access.py`, `tests/admin/test_tutor_access_route.py`, `frontend/…/liveState.test.ts`; real-model smoke `scripts/tutor_live_smoke.py` and a scripted browser run pass locally. **Not verified:** real microphone + loudspeaker (echo), phone, iOS — owner's [manual test](specs/004c-tutor-live-engine/manual-test.md). Migration 0061 is on production; the engine stays off until `TUTOR_LIVE_ENABLED=true` is set |
| **Exam practice** (gated JLPT N5 mock exam, results, score prediction) | [spec 005](specs/005-exam-practice/spec.md), [manual test](specs/005-exam-practice/manual-test.md) | **Deployed** 2026-12-01 (from branch `feat/005-exam-practice`, stacked on 004c) | `backend/tests/exam/` (124), `frontend/src/features/exam/model/view.test.ts`, `frontend/src/app/examAccess.test.tsx`; local headless-browser run 2026-11-30. Production migrated to 0064 on 2026-12-01. The owner ran the choukai warm-up the same day: 114 clips made, 9 already stored. **Readable review (US-005-6, AC-005-14…16)** built after the owner's first mock exam, deployed 2026-12-02 (api `nihonjung-api-00033-g56`): explanations in both app languages, furigana + romaji on answered items (`tests/utils/test_kana.py`, `tests/exam/test_exam_reading.py`, seed and API tests in `tests/exam/`, `frontend/src/features/exam/ItemReview.test.tsx`; local headless-browser run at 400 px). No runtime tokenizer: curated readings drafted with fugashi offline and checked by hand; grammar items read from `token_romaji`. **Translations (US-005-7, AC-005-17/18)** deployed 2026-12-02 (api `nihonjung-api-00034-zbh`): a translation line in the app language under each romaji line, passages line by line; vocab from the row's gloss, bank grammar from the exercise's meaning, curated set A written into the seed (`tests/exam/test_exam_reading.py`, `test_exam_seed.py`, `test_exam_api.py`, `frontend/…/model/view.test.ts`, `ItemReview.test.tsx`; local headless-browser run at 400 px in ID and EN; read-only production check after the deploy: all 1,067 bank items carry translations, and the owner's mock exam shows them on 66 of 67 items). **Choice notes (US-005-8, AC-005-19/20)** deployed 2026-12-03 (api `nihonjung-api-00035-kmc`): every choice of 漢字読み, 表記, 文法 もんだい1 and 文章の文法 carries a note in the app language (a wrong reading names the kana that slipped or the word it belongs to; a look-alike names the swapped kanji; a particle or grammar form says what it does), from code and repository data, never a model: `exam_rules.slip_kind`, `exam_notes.py`, `choice_glossary.json` (113 entries), `look_alike_kanji.json` (149 kanji; the kanji table was not used because it glosses some kanji from a compound, 牛 = susu); a corrected curated item matches copies stored with its earlier text (`previous_prompts`, set for `a-bunpou_1-04`). Tests: `tests/exam/test_exam_notes.py`, `test_exam_rules.py`, `test_exam_seed.py`, `test_exam_api.py` (`backend/tests/exam/` now 190), `frontend/…/ItemReview.test.tsx`; local headless-browser run at 400 px in ID and EN; read-only check against production data with the new code: 0 of 3,624 such choices in the bank without a note, and 0 in the owner's mock exam (25 kanji and particle items, `a-bunpou_1-04` included). Read-only check on production after the deploy: every one of the 1,067 bank items (800 vocab, 200 grammar, 67 curated) has readings and both explanations with no kanji left bare; the owner's submitted mock exam gets readings on 66 of 67 items (`a-bunpou_1-04` keeps its old text, as AC-005-16 says). The owner's phone test ([manual test](specs/005-exam-practice/manual-test.md) §3) is not done yet. **Deviations, recorded in the spec/plan:** vocab is scoped by `sources.jlpt` (no chapter link); `listen_choose` not used; the meaning of a mapped exercise sits under its complete sentence (it was the explanation until US-005-7); choukai audio is cached by a stable GCS key, not `audio_assets`; prediction lives in `exam_prediction.py`; the next section starts when the learner starts it (new route `…/sections/:n/open`); practice grades only answered items. Constitution P12 exception: only inside `/exam` |
| Notifications, streak | `backend/docs/33`, `35` | Deployed | `tests/notifications` (5) |
| Dashboard, admin | `backend/docs/15` | Deployed · Partial | `tests/dashboard` (9), `tests/admin` (2) |
| PWA (all features) | `frontend/docs/*` | Deployed · **Partial** | 29 frontend tests in four files (clip player, IME logic, `KanaField`, `KanaInput`). Everything else has no component, e2e or contract test |
| Evals framework (DeepEval) | [`15`](15-testing.md) §4 | Built | one suite; `tests/evals/test_dataset_valid.py` gates the dataset |

## Gaps (ordered by risk)

1. **Thirteen of fifteen prompts have no eval** ([`06`](06-agent-design.md) §2). Tutor and
   lesson generation ship model output nobody measures — and the tutor takes speech as input
   exactly like the translator did, so it very likely has the same spoken-injection defect.
2. **The frontend has almost no tests.** Wire types are hand-maintained with nothing checking
   them against `backend/docs/10`.
3. ~~Production data polluted by the v4 explain prompt.~~ **Repaired 2026-11-15**: 274
   candidate rows audited on production, 65 held Indonesian in `gloss_en`; each was moved to
   `gloss_id` where that was empty and given an English gloss
   (`scripts/repair_explain_glosses.py`, plan reviewed row by row before applying; the plan file
   with the before-values is kept locally in `backend/data/repair-backups/`, not in git). The
   local database copy still has the old rows until the next prod→local sync. Spec 001
   was deployed on 2026-12-01, so the check can now be repeated once to catch rows v4 wrote until then.
4. **Kanji rows without readings** (236 locally). Enrichment spec needed.
5. **TTS clip quality** is unmeasured; the reported "duplicated audio" is fixed on the client
   ordering side, and a TTS→STT round-trip eval would show whether the provider also doubles
   short clips.
6. Coverage floors, layer-rule enforcement (import-linter) and contract tests are not in
   `make check`.
7. The ADRs live as sections of two long files; `docs/adr/README.md` indexes them but they do
   not follow the one-file-per-decision template.

## Next specs (proposed order)

| # | Spec | Why first |
|---|---|---|
| 004 | AI Tutor: duplex, interruptible voice — [analysis](specs/004-tutor-duplex-voice/analysis.md) awaiting decisions. Starts with tutor evals + voice metrics (was listed here as its own spec) and three spikes (echo, Gemini Live, baseline) | owner request 2026-11-15; same input path as the translator defect |
| 008 | Kanji audio round-trip eval | closes gap 5 with evidence; needs Google voice credentials |
| 006 | Kanji data completeness (readings, English mnemonics) | closes gaps 3–4; removes the remaining 撃 eval failures |
| 007 | Frontend contract + component tests | gap 2 |

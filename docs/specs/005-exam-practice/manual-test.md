# Exam practice — deploy steps and manual test guide

For spec [005](spec.md). What the automated checks cover is in §4. This guide covers what a person
with the real app, a phone and headphones has to check.

## 1. Deploy (one time)

The branch `feat/005-exam-practice` is stacked on `feat/004c-tutor-live-engine`. Deploying it also
ships 004c's code. The live tutor stays off unless `TUTOR_LIVE_ENABLED=true`.

Production was at migration `0061_quotas_tutor_engine` on 2026-11-30 (read with
`ENV_FILE=.env.production uv run alembic current`). This spec adds `0062`–`0064`.

**Done 2026-12-01:** steps 1–3 (production at `0064_exam_answers`, api revision
`nihonjung-api-00032-697`, PWA on Firebase Hosting). Step 4 was run by the owner the same day: 114 clips made, 9 already stored.
To roll the api back: `gcloud run services update-traffic nihonjung-api --project nihonjung
--region asia-southeast1 --to-revisions nihonjung-api-00031-wv5=100`. The migrations can stay:
the older api ignores the new column and tables.

**Done 2026-12-02:** the readable review (steps 2 and 3 only, no migration): api revision
`nihonjung-api-00033-g56`, PWA on Firebase Hosting. To roll the api back to the first exam release:
`gcloud run services update-traffic nihonjung-api --project nihonjung --region asia-southeast1
--to-revisions nihonjung-api-00032-697=100`. The owner's mock exam from 2026-12-01 shows readings
on 66 of 67 items; `a-bunpou_1-04` was answered with its old prompt, so it stays as it was.

**Done 2026-12-02 (evening):** translations (US-005-7), steps 2 and 3 only: api revision
`nihonjung-api-00034-zbh`, PWA on Firebase Hosting. Roll back with `--to-revisions
nihonjung-api-00033-g56=100`. Read-only check: all 1,067 bank items carry translations; the
owner's mock exam shows them on 66 of 67 items (the same `a-bunpou_1-04`).

**Done 2026-12-03:** choice notes (US-005-8), steps 2 and 3 only: api revision
`nihonjung-api-00035-kmc`, PWA on Firebase Hosting. Roll back with `--to-revisions
nihonjung-api-00034-zbh=100`. Before the deploy, a read-only run of the new code against
production data: no choice of a kanji or particle item without a note, in the bank (3,624) or in
the owner's mock exam (`a-bunpou_1-04` included). After it: the live bundle carries the note
rendering, the api answers 401 without a token, no error in the new revision's logs.

| # | Step | Command / where |
|---|---|---|
| 1 | Run the three migrations: `quotas.exam_access`, `exam_sessions`, `exam_answers` | `cd backend && ENV_FILE=.env.production uv run alembic upgrade head` |
| 2 | Deploy the api | `scripts/deploy-backend.sh` |
| 3 | Deploy the PWA | `scripts/deploy-frontend.sh` |
| 4 | Optional. Warm the choukai audio: 24 items, 123 lines, 2,522 characters (a few cents, once). Clips already stored are fetched, not billed again. Without this step each clip is made on its first play and then stored | `cd backend && GCS_BUCKET=nihonjung-materials ENV_FILE=.env.production uv run python -m scripts.exam_synth_audio` (`--dry-run` only counts). The bucket must be given: `.env.production` does not set it, and without it nothing is stored |
| 5 | Access: admins always have it. For anyone else: app → Admin → **📝 Akses Ujian** → tick their row | — |

Before step 1, the api still starts and `/me` works: `exam_access` reads as false for learners.
But `/exam` needs the two tables, so run step 1 before anyone opens it.

**Audio allowance.** Choukai clips count against the daily audio limit like lesson audio
(about 0.12 s per character). One full listening section is about 300 s. The default daily limit
is 600 s, and admins with `quotas.enabled=false` are not limited.

**To switch it off for one person:** untick their row. **For everyone:** there is no global switch;
untick every learner (admins always see it).

## 2. Try it locally first (nothing on production is touched)

`backend/.env` points at the local database (`localhost/nihonjung`).

```bash
cd backend && uv run alembic upgrade head   # once: local schema (already at 0064 on this machine)
make dev                                    # api on :8080
cd frontend && pnpm dev                     # PWA on :5173 → http://localhost:5173/exam
```

Sign in as usual. Admins see the **Ujian** tab. Choukai audio uses the real Google TTS from your
local credentials.

## 3. Manual script (tick as you go)

| # | Do | Expect | AC |
|---|---|---|---|
| 1 | As a learner without access, look at the tab bar, then open `/exam` | No **Ujian** tab; `/exam` sends you home | 005-1 |
| 2 | Admin → **📝 Akses Ujian** → tick that learner; they reload | The tab appears | 005-3 |
| 3 | **Ujian** → **Mulai simulasi** | Part 1 of 3, 文字・語彙, 21 questions, timer from 20:00 | 005-4 |
| 4 | Answer a few, open **Lembar jawaban**, jump around, tap **Keluar**, come back via **Lanjutkan simulasi** | Answers kept, the timer kept running | 005-5 |
| 5 | **Akhiri bagian ini** → confirm | Break screen 🍵; part 2's 40 minutes start only on **Mulai bagian 2** | 005-5 |
| 6 | In part 2, find a ★ question (もんだい2), a reading passage and the 情報検索 table | Four blanks with ★; the passage and table are readable on a phone | 005-4 |
| 7 | Part 3: play a もんだい1 clip with headphones | Narrator, woman and man in different voices; the question is repeated at the end; **Putar audio** cannot be pressed again | 005-6 |
| 8 | A もんだい3/4 item | The choices are only 1–2–3 buttons; the audio says いち/に/さん and the options | 005-6 |
| 9 | Let a part's timer run out (or wait out a short one) | The part closes by itself; late answers are refused | 005-5 |
| 10 | Finish part 3 | Results: 言語知識・読解 /120, 聴解 /60, total /180 with pass marks 38/19/80, "Perkiraan, bukan skor resmi", by-type bars, the weakest three, the walkthrough with Indonesian explanations | 005-7, 005-8 |
| 11 | **Ulangi yang salah** → **Lihat daftar**, then **Latih ulang**, answer one right | The missed item leaves the list | 005-9 |
| 12 | Practice **聴解** and **文字・語彙** | Key and explanation right after each answer; audio can be replayed | 005-13 |
| 13 | After at least 15 answers in each part, look at **Perkiraan skor** | Estimate, range, pass marks and chance to pass, labelled as an estimate; before that it says the data is not enough | 005-10, 005-11, 005-12 |
| 14 | Phone, iOS Safari: steps 3, 7 and 10 | Layout fits; audio plays after the tap | — |
| 15 | Practice any part and answer a question | Furigana over every kanji in the question and the choices, a romaji line under each; grammar items show **Kalimat lengkap**; choukai shows the transcript with furigana, spoken choices included | 005-15 |
| 16 | Results → **Pembahasan**, then switch the app language (ID ⇄ EN) | Every choice marked ✓ benar / ✗ jawabanmu; the explanation changes language; 表記 look-alike kanji have no reading | 005-14, 005-15 |
| 17 | Open the results of a mock exam taken before 2026-12-01 | Furigana and English there too | 005-16 |
| 18 | Practice **読解** or **聴解**, answer a question, then open **Ulangi yang salah** in ID and in EN | Under each romaji line a translation in the app language: the question, each choice, each transcript line, the passage line by line (blanks stay blanks) | 005-17 |
| 19 | Practice **文法** and answer a grammar question from the lesson bank | **Kalimat lengkap** shows its meaning; the explanation does not repeat it | 005-17 |
| 20 | Results of the mock exam → **Pembahasan**, もんだい1 漢字読み, in ID and in EN | Every choice has a note: the key its meaning, a wrong reading which kana slipped (が seharusnya か) or which word it reads (with furigana) | 005-19 |
| 21 | The same for もんだい2 表記 | A look-alike has no furigana or romaji; its note names the swapped kanji with a reading and a meaning (体 (タイ・からだ) = tubuh, mirip 休) | 005-19 |
| 22 | The same for 文法 もんだい1 (particles), including `a-bunpou_1-04` (あの はし…わたって ください) | Every particle or form says what it does (を: penanda objek …); `a-bunpou_1-04` now has furigana, romaji and notes, its question line unchanged | 005-19, 005-20 |

## 4. Already covered by automated checks

- Backend, `backend/tests/exam/` (124 tests): access rule and gate on every `/exam` route, admin
  endpoints and `/me`, the seed (67 items, every mondai at its official count), distractor rules,
  the bank (layout, passage groups, shortfall, no key in the payload), choukai audio keys and
  voices, grading (pass marks at/below/above, weights, order independence), prediction (14/15/16
  boundary, recency, weights), the session API (deadline + 29/30/31 s, the break between parts,
  submit, review, history, foreign session 404, metered audio).
- Frontend: `features/exam/model/view.test.ts` (view logic) and `app/examAccess.test.tsx`
  (tab and route guard).
- 2026-11-30, local run against the local database with headless Chrome at 400 px:
  home → mock exam → break → part 2 (★, passage, table) → part 3 audio (real Google TTS) →
  results → practice feedback → review. Two display defects found there were fixed (`072ae75`),
  and a weak reading-item pattern was fixed (`0d9fe4d`). Screenshots were not committed.
- Production data (read-only, 2026-11-30): the bank builds 692 / 120 / 117 / 96 items for
  moji_1 / moji_2 / bunpou_1 / bunpou_2, and a full mock exam has no shortfall.

## 5. Known limits

- Choukai, dokkai, 文脈規定, 言い換え and 文章の文法 come only from curated set A, so a second mock
  exam repeats them. The listening prediction will then read high. A set B is the follow-up.
- The play-once rule is remembered per browser session; a new tab can play a clip again.
- Not verified: iOS Safari audio, and a real phone on mobile data.
- Grammar items from the exercise bank have no Indonesian note of their own: their Indonesian
  explanation points to the complete sentence and its meaning; the English one is the exercise's
  own note. No model writes or translates anything at runtime.
- Curated set A's translations were written into the seed with Claude Code during authoring and
  have not been read by a native speaker; step 18 is the owner's check.
- In practice, the translation of a passage shared by two questions (dokkai もんだい5) is shown
  after the first answer, which also helps with the second.
- The particle glossary (`choice_glossary.json`) and the look-alike kanji list
  (`look_alike_kanji.json`) were written with Claude Code during authoring and have not been read
  by a native speaker; steps 20–22 are the owner's check. A new grammar choice in the lesson bank
  that is not in the glossary shows no note until an entry is added.
- A wrong reading that is neither a slip nor another word's reading (そとくに for 外国) gets the
  plain note "Bukan bacaan kata ini."; it does not say that each kanji was read on its own.
- In practice, a choice note shows after the answer, the same as the translation.
- Some curated explanations quote the sentence's meaning that the translation line now shows too.
- A reading is as good as its source: a vocab row with a wrong reading (locally 叩く/たたき) shows
  that reading over the whole word.
- The readable review and its translations need no migration: deploy the api and the PWA (steps 2 and 3).

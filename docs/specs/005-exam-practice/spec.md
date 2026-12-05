# Spec 005 — Exam practice: a gated N5 mock exam with results and a score prediction

| | |
|---|---|
| **Status** | Approved by the owner 2026-11-30 (incl. the P12 exception); deployed 2026-12-01 from branch, not merged |
| **Priority** | P0 (owner's JLPT N5 exam is Sunday 6 Dec 2026) |
| **Owner** | project owner |
| **Depends on** | — (independent of 004*) |
| **Requirements** | new: FR-EXAM-1…6 |
| **Design** | `backend/docs/05` (two new tables), `backend/docs/10` (§Exam), `frontend/docs/08` (one route), constitution P12 (exception below) |

## Summary

A mock-exam area inside the app for **allowlisted users only**: a full timed simulation in the
real JLPT N5 layout (three sessions, 20/40/30 min, every *mondai* type), practice per section,
graded results with explanations, and a **deterministic score prediction** (0–180, per-section
minimums, pass likelihood) computed from the learner's own attempts.

Questions come from data the app already owns, never invented at request time:
1. **Curated set A** (67 items, every mondai, incl. dokkai and choukai scripts) shipped as a
   versioned JSON seed. Origin: the prototype at the owner's private artifact "Simulasi JLPT N5".
2. **Derived from `vocab`** whose source is tagged N5 (`sources.jlpt`; `vocab` has no chapter
   link): 漢字読み (word → reading) and 表記 (reading → written form) with code-generated
   distractors (dakuten, small っ, long vowels, small ゃゅょ, look-alike kanji).
3. **Existing `exercises`** in published N5 chapters: `mcq`/`fill_blank` (grammar) → 文法形式,
   `build_sentence` → 文の組み立て. The explanation shown is the full sentence and its
   Indonesian meaning (`content.meaning_id`), because `explanation_id` often holds a note key
   (e.g. `exp_2`) rather than text. `listen_choose` is **not** used: the five N5 rows are word-order
   tasks with placeholder audio ids, not a 聴解 format.

Choukai audio for curated scripts is synthesised with the existing Google TTS provider (a narrator,
a female and a male voice, configured), one clip per line, stored under a stable GCS key
(`exam/<set>/<item>/<line>.mp3`) so each clip is billed once; `scripts/exam_synth_audio.py` warms
the cache before practice days. The clip is metered like lesson audio.

## Constitution exception (P12)
P12 forbids showing a JLPT level in the UI. This area **is** JLPT practice and is visible only to
users an admin enables, so it may say "JLPT N5". Nothing outside `/exam` changes; the nav entry
is absent for everyone else. Approved by: owner, 2026-11-30.

## User stories

### US-005-1: Only enabled users see exam practice
- **AC-005-1** Given a learner without exam access, when they call any `/exam/*` endpoint, then
  403 `exam_not_enabled`; the nav shows no exam entry and `/exam` redirects home.
- **AC-005-2** Given an admin, then exam access is always on.
- **AC-005-3** Given the admin page "Exam access", when an admin toggles a user, then `/me`
  reports `exam_access` accordingly on that user's next fetch.

### US-005-2: Full simulation like the real test
- **AC-005-4** Starting a simulation returns three sections in order (文字・語彙 20 min,
  文法・読解 40 min, 聴解 30 min) with mondai counts matching the N5 layout (21/22/24 ± bank
  limits), each item **without** its answer key or explanation.
- **AC-005-5** The server stores each answer; a section is closed when the learner ends it or
  its deadline (server time + 30 s grace) passes; answers after close are rejected.
- **AC-005-6** In simulation, each choukai clip may be played once (client rule); mondai 3–4
  options are audio-only.

### US-005-3: Results
- **AC-005-7** Submitting returns per-item correctness, the key, the explanation (AC-005-14), and
  scores: 言語知識・読解 0–120, 聴解 0–60, total 0–180, with pass flags for 38 / 19 / 80.
- **AC-005-8** Results break accuracy down per mondai and list the weakest three.
- **AC-005-9** Wrong or blank items go to the learner's review list; a correct retry removes them.

### US-005-4: Score prediction
- **AC-005-10** `GET /exam/prediction` returns, per scoring section and total, a point estimate
  and an 80 % range, plus a pass likelihood, computed by tested code from the learner's last
  attempts (simulations weighted over practice, recent over old).
- **AC-005-11** With fewer than 15 answered items per section the prediction says
  "not enough data" for that section instead of a number.
- **AC-005-12** The UI labels it "Perkiraan, bukan skor resmi".

### US-005-5: Practice
- **AC-005-13** Practice per section or per mondai shows the key and explanation right after
  each answer and allows replaying audio.

### US-005-6: A review a beginner can read (owner request 2026-12-01, after the first mock exam)
- **AC-005-14** Every explanation exists in Indonesian and English; practice feedback, results
  and the review list show the one matching the app language. Japanese words with kanji inside an
  explanation carry their kana reading.
- **AC-005-15** Once an item is answered in practice, or its session is submitted, or it is on the
  review list, its Japanese text (question, passage, question line, choices, transcript, and the
  complete correct sentence for grammar items) is shown with furigana over every kanji and a romaji
  line. The reading of a 漢字読み target is the item's key. Before that, the item payload carries
  **no** reading (it would give 漢字読み answers away).
- **AC-005-16** Items stored in sessions before this change get the same readings and English
  explanation when the bank still holds an item with the same id and the same text.

### US-005-7: Translations in the review (owner request 2026-12-02, after the readable review)
- **AC-005-17** Wherever AC-005-15 shows a romaji line, a translation line in the app language
  follows it (the other language when only that one exists): the question sentence, each passage
  line, the question line, each transcript line, the complete sentence of a grammar item, and each
  choice that is a word or a sentence. Particles, sentence fragments, readings and look-alike
  kanji get no translation. Vocabulary items translate the target word with the vocab row's own
  meaning; bank grammar items translate the complete sentence with the exercise's own meaning;
  curated set A carries translations written into the seed. Passage blanks stay blanks in the
  translation (a filled translation would answer the other questions on that passage). Like the
  readings, no translation is sent before an item is answered.
- **AC-005-18** A stored session copy shows the bank's current readings, translations and
  explanations whenever the bank holds an item with the same id and the same text, so sessions
  stored with readings but before translations get them too (extends AC-005-16).

### US-005-8: Every choice of a kanji or particle question explained (owner request 2026-12-03)
- **AC-005-19** In review, every choice of a 漢字読み, 表記, 文法 もんだい1 and 文章の文法 item carries
  a short note in the app language under it (in `JaText.meaning_*`): a particle or grammar form
  says what it does (に: time, destination, receiver); a word gives its meaning, with furigana when
  it has kanji; a wrong reading says which slip it is (voicing mark, small っ, long vowel, small
  ゃゅょ) or, when it is another word's reading, names that word and its meaning; a look-alike
  spelling has no furigana or romaji (it is not a word) and its note names the swapped kanji with
  a reading and meaning. Notes come from code and data, never from a model: slip kinds from the
  distractor rules, words from the vocab table, look-alike kanji from a list written into the
  repository (not the kanji table, whose single-kanji glosses sometimes come from a compound:
  牛 = susu, 白 = menarik), particles and grammar forms from a glossary written into the
  repository. A note written into
  the curated seed wins over a generated one.
- **AC-005-20** A curated item whose text was corrected keeps its earlier text in the seed, and a
  stored copy with that earlier text still takes the bank's readings and notes (its question line
  stays as the learner saw it).

## Out of scope
- Model-generated new questions (would need an eval first; P2).
- N4 and above; furigana during an open question; offline mode.
- Showing exam data to admins about other users (only their own).

## Edge cases
- Bank smaller than a mondai's official count → serve what exists, report the shortfall in the
  session payload; scores scale on items served.
- Derived item whose distractors collide with the answer → dropped by code, never shown.
- TTS unavailable → choukai item ships its transcript and the client shows it instead of audio.
- Choukai and dokkai come only from curated set A, so repeated simulations repeat them; the
  prediction may overstate listening after several attempts. A set B is the follow-up.
- Learner closes the tab mid-simulation → session can be resumed until its last deadline.

## Change log
| Date | Change | Why |
|---|---|---|
| 2026-11-30 | Draft | Owner request: in-app, allowlisted exam practice with results and prediction |
| 2026-11-30 | Approved; sources adjusted to the data (vocab via `sources.jlpt`, no `listen_choose`, explanations from `meaning_id`, audio cached by stable GCS key) | Local data check before T005-01 |
| 2026-11-30 | Built: next section starts on the learner's tap (break costs no time); reading items need a kana slip | Local visual run |
| 2026-12-01 | Deployed: migrations 0062–0064 on production, api revision `nihonjung-api-00032-697`, PWA on Firebase Hosting | Owner's go |
| 2026-12-01 | US-005-6 added: explanations in both app languages; furigana and romaji in review views | Owner, after the first mock exam |
| 2026-12-01 | Curated item `a-bunpou_1-04` fixed: its prompt carried the key (はしを（　）, key を); now はし（　） | Found while writing its readings |
| 2026-12-02 | Deployed US-005-6: api revision `nihonjung-api-00033-g56`, PWA on Firebase Hosting, no migration | Owner's go |
| 2026-12-02 | US-005-7 added: a translation line in the app language under the romaji line | Owner: "tidak hanya romaji", like the corpus modules |
| 2026-12-02 | Deployed US-005-7: api revision `nihonjung-api-00034-zbh`, PWA on Firebase Hosting, no migration | Owner's go |
| 2026-12-03 | US-005-8 added: notes on every choice of kanji and particle questions; corrected items match their earlier text | Owner, after checking the translations: kanji and particle choices had none |
| 2026-12-03 | AC-005-19: look-alike kanji notes read from a list in the repository, not the kanji table | Checked against production: the kanji table glosses 牛 as susu, 白 as menarik, 上 as pandai |
| 2026-12-03 | Deployed US-005-8: api revision `nihonjung-api-00035-kmc`, PWA on Firebase Hosting, no migration | Owner's go |

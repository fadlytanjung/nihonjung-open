# Spec 003 — Candidate bar: katakana and kanji while typing

| | |
|---|---|
| **Status** | Ready (requested by the owner 2026-11-15; review before merge) |
| **Priority** | P1 — learners cannot write katakana or kanji in a typed answer |
| **Owner** | project owner |
| **Depends on** | — |
| **Requirements** | F15 lessons (`docs/02-features.md`); typed exercises `fill_blank`, `transform`, `translate`, `speak` fallback |
| **Design** | [`frontend/docs/32`](../../../frontend/docs/32-feature-lesson-player.md) · [`backend/docs/42`](../../../backend/docs/42-lessons-delivery-api.md) §4 · [`backend/docs/10`](../../../backend/docs/10-api-contract.md) |

## Summary

Typing romaji in a lesson answer field turns into hiragana (`gakusei` → `がくせい`) and stops
there. A learner without a Japanese keyboard cannot write `学生` or `コーヒー`, so the answer on
screen never looks like the Japanese they are learning to read.

Grading is mostly unaffected, which was checked rather than assumed (local copy of the exercise
bank, 2026-11-15): answer sets normally hold both spellings (`["はな", "花"]`) and katakana is
folded to hiragana before comparing. Of 488 typed exercises, 4 accept **only** a kanji spelling
(1 `translate_word`, 3 `transform`) and are therefore unanswerable without this bar. Those four
are a content defect and are listed under Out of scope.

This spec adds a candidate bar above the field, the way a Japanese keyboard (and Duolingo's
typed exercises) works: as the learner types, the bar offers the katakana form and the kanji
words from our own library that match what was just typed; a tap replaces the typed kana.

## User stories

### US-003-1: I can choose katakana or kanji for what I typed
- **AC-003-1** Given I have typed kana at the end of the field, then the bar offers the
  katakana form of that trailing kana run (`こーひー` → `コーヒー`), without a network request.
- **AC-003-2** Given the trailing kana ends with the reading of a word or kanji in the library
  (`わたしはがくせい` ends with `がくせい`), then the bar offers that word (`学生`), longest
  match first, at most 8 candidates, each shown with nothing but its surface.
- **AC-003-3** Given I tap a candidate, then only the kana it stands for is replaced
  (`わたしはがくせい` → `わたしは学生`), the rest of the field is untouched, and focus stays in
  the field so I can keep typing.
- **AC-003-4** Given the trailing kana — or its last three to six kana — is the beginning of a
  library reading (`がくせ`, `わたしはがくせ`), then the bar also offers the completed word
  (`学生`) after the exact matches, replacing only that tail.
- **AC-003-5** Given the field ends with an unfinished romaji letter (`がくs`), a kanji, or is
  empty, then the bar shows no candidates and keeps its height, so the layout does not jump.
- **AC-003-6** Given a candidate was chosen, when I keep typing, then new candidates are
  computed only from the kana typed after it.

### US-003-2: Suggestions are safe and cheap
- **AC-003-7** Given a candidate request, then it is answered from Postgres only — no model
  call, no quota — for an authenticated user, with `q` limited to 24 characters.
- **AC-003-8** Given a query of one kana, then only whole-query matches are returned (no
  single-kana suffix noise such as every word ending in `い`).
- **AC-003-9** Given the kanji recall card, then the same bar is shown above the reading
  field, but a word that contains the kanji on the card is never offered — it would confirm the
  answer. The katakana spelling and words written with *other* kanji are offered.
- **AC-003-10** Given I picked a candidate on the kanji recall card, when I press Check, then
  the reading it stands for is what is checked (`何` → `なに`), because that field's answer is a
  reading; the field keeps showing what I picked.

## Out of scope

- A real IME (segmentation of a whole sentence, conversion of several words at once, learning
  the user's choices). The bar converts the trailing word only.
- Words that are not in our library. Candidates come from `vocab` and `kanji`; the library is
  what the lessons teach.
- The 4 exercises whose answer set has no kana spelling: fix the rows (add the reading) in the
  content studio; the grader itself needs no change.
- Mixed-script library readings (`バスてい`) are matched only when typed the same way.

## Edge cases

- The same reading has several words (`あつい` → 暑い, 熱い, 厚い): all are offered.
- A library row whose surface is its own reading (pure kana) is not offered — nothing to convert.
- Readings with dictionary marks (`まる.い`, `〜にん`) are matched on the cleaned reading.
- Desktop users with a real Japanese IME: while the OS is composing, the bar stays out of the way.

## Change log
| Date | Change | Why |
|---|---|---|
| 2026-11-15 | Created | Owner request: katakana and kanji options while typing, like Duolingo |
| 2026-11-15 | AC-003-4 widened to the tail of a sentence | The first version only completed a word when it was the whole field |
| 2026-11-15 | AC-003-9 reversed, AC-003-10 added: the bar is on the kanji recall card too | The owner tested on the kanji card and expected it there. The first version left it out to avoid leaking the answer; filtering the card's kanji and checking the reading keeps that guarantee |

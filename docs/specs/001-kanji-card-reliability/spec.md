# Spec 001 — Kanji card reliability: explanation, language and audio

| | |
|---|---|
| **Status** | Ready (pending owner approval — see gate in `plan.md`) |
| **Priority** | P0 — broken in production |
| **Owner** | project owner |
| **Depends on** | — |
| **Requirements** | F3/F4/F5 kanji SRS (`docs/02-features.md`); global rule "no JLPT in UI" |
| **Design** | [`backend/docs/31`](../../../backend/docs/31-kanji-rich-review.md) §6–7 · [`frontend/docs/27`](../../../frontend/docs/27-feature-kanji-rich-review.md) · [`docs/15`](../../15-testing.md) §4 |

## Summary

The kanji SRS card is the most-used screen and three things on it fail in production: the
Explain tab comes back in the wrong or a mixed language, it shows readings the database does
not hold, and the reading audio plays twice, plays a different reading than the card shows, or
does not play at all. None of these was caught because the explain call had no test and no
eval, and the frontend has no tests.

This spec fixes the three defects and puts the checks in place that would have caught them.

### Evidence (recorded 2026-11-15)

Baseline eval, shipped model `gemini-3.1-flash-lite`, prompt `kanji_explain_v4`, 8 kanji × 2
languages (`backend/evals/reports/2026-11-15T055804Z-kanji-explain-baseline-v4.json`):

| Metric | Pass | What failed |
|---|---|---|
| delivered | 16/16 | — |
| complete | 16/16 | — |
| language | 12/16 | 4 of 8 English lessons carry Indonesian glosses, sentences or mnemonic |
| readings | 8/16 | `reading_hint` such as `訓 … · 音 … ふ (fu), ぶ (bu)`; invented readings (`ゲキ` for 撃, `キ` for 嬉); `speak_text` `げき` when the card says `う` |
| presentation | 16/16 | — |
| lesson_quality (judged) | 9/16 | mostly the two rows above |

Root causes, each confirmed in code:

| # | Defect | Cause |
|---|---|---|
| 1 | Indonesian in English lessons | The prompt tells the model to prefer `gloss_id` and to reuse the stored mnemonic, and both are Indonesian material text (`app/prompts/kanji_explain.md` rules 0 and 4). |
| 2 | The leak spreads | `ContentRepo.add_explain_examples` stores the model's gloss in the column for `ui_lang`, so an Indonesian gloss from an English lesson is written to `vocab.gloss_en` and fed to the next lesson. |
| 3 | Wrong readings on screen | `reading_hint` and `speak_text` are written by the model. Readings are data and belong to code. |
| 4 | Audio differs from the card | The study sheet speaks `explain.speak_text` when the explain call has returned and `primary_reading` before that, so the same button says two different things. |
| 5 | Audio plays twice | `useKanjiAudio.play` has no request ordering: two taps start two fetches and both clips play. |
| 6 | Audio silently missing | A failed fetch is replaced by a 440 Hz beep and no message; an empty reading makes the button a no-op; dotted readings (`まる.い`) are sent to TTS as written. |
| 7 | "Explanation not available yet" | A failed explain call and "no data" render the same sentence with no retry. |
| 8 | Indonesian mnemonic on the English reveal card | `kanji.mnemonic` is Indonesian material text and `RevealPanel` shows it for every `ui_lang`. |

Not reproduced: an explain call that returns nothing. All 16 baseline calls returned a lesson
and production logs for 2026-10-20…11-15 show only `200` for `/explain`. Defect 7 is the most
likely thing a learner would describe that way; AC-001-1 and AC-001-9 cover it either way.

## User stories

### US-001-1: I get an explanation, in my language
As a learner I open **Explain** on a kanji card and read one lesson, entirely in the language my
app is set to.

- **AC-001-1** Given a kanji with at least one reading and a meaning, when I request its
  explanation, then I receive a lesson or a `503 service_unavailable` error — never a lesson
  that failed the checks below, and a failed lesson is never cached.
- **AC-001-2** Given a returned lesson, then `headline`, `meaning_summary`, `mnemonic` and
  `reading_guide` are non-empty, `reading_guide` is at least 200 characters, and every sample
  word contains the kanji and has a kana reading, romaji and a gloss.
- **AC-001-3** Given `ui_lang` is `en` (or `id`), then no prose field and no sentence gloss of
  the lesson is detected as Indonesian (or English) by `app/utils/lang_detect.py`.
- **AC-001-4** Given a compound in the library has glosses in both languages, when it is used
  as a sample word, then its gloss is the library gloss for `ui_lang`; given the library has
  only the other language, then the model translates it and the other-language text never
  appears in the lesson or is written back to the library under the wrong column.
- **AC-001-8** Given `ui_lang` is anything other than `id` or `en`, when I request an
  explanation, then the request is rejected with `400 validation_error`.

### US-001-2: The readings I see and hear are the card's readings
- **AC-001-5** Given any lesson, then `reading_hint` is built by code from the kanji row as
  `訓 <kun…> · 音 <on…>` (a side with no readings is omitted, okurigana marks removed) and
  contains nothing else.
- **AC-001-6** Given any lesson, then `speak_text` is the card's primary reading (first kun,
  else first on in hiragana), in kana only; the model does not choose it.
- **AC-001-7** Given a sample word whose surface is in the library, then its reading is the
  library reading.

### US-001-3: The speaker button plays the reading once, or tells me why not
- **AC-001-10** Given I tap a speaker button twice quickly, or tap two different buttons, then
  at most one clip is audible and it is the last one I asked for.
- **AC-001-11** Given the same text was already fetched in this study sheet, when I tap it
  again, then it replays without another request.
- **AC-001-12** Given the clip cannot be fetched or played, then I see a short message in my
  language and hear nothing — no substitute tone.
- **AC-001-13** Given the study sheet is open, then the main speaker button speaks the card's
  primary reading before and after the explanation loads, and is disabled when the kanji has no
  reading.
- **AC-001-14** Given a reading with okurigana or separator marks (`まる.い`, `ひと-`), when it is
  sent to `/kanji/{char}/speak`, then the marks are removed before synthesis; given text with no
  Japanese in it, then the request is rejected with `400 validation_error` and nothing is synthesized or metered.

### US-001-4: Errors look like errors
- **AC-001-9** Given the explain request failed, then the Explain tab says so and offers
  **Retry**; "not available" is shown only when there is nothing to request.
- **AC-001-15** Given `ui_lang` is `en`, then the reveal card does not show the Indonesian
  material mnemonic.

## Out of scope

- Kanji rows with no readings at all (236 of 1,067 locally). No SRS card points at one today;
  filling them is the enrichment pipeline (`backend/docs/37`) and gets its own spec.
- Readings the library is missing (撃 has no `ゲキ`). The lesson teaches what the library holds.
- Translating stored mnemonics into English ahead of time.
- Prompt front matter for the other fourteen prompts, and evals for translator, tutor and
  content generation — listed as next specs in `docs/20-implementation-status.md`.
- TTS clip quality itself (a round-trip TTS→STT eval is proposed in `docs/15` §4.5).

## Edge cases

- A kanji with only on-readings or only kun-readings: the hint has one side.
- A kanji with no compounds: the model may propose at most two beginner words; they are checked
  like any other (contain the kanji, kana reading) and the lesson is marked `grounded: false`.
- The model returns no parseable output, or fails the checks twice: `503`, nothing cached,
  tokens of both attempts are still metered to the caller.
- A mnemonic stored in Indonesian when `ui_lang` is `en`: passed to the model as source
  material to retell in English, never copied.

## Change log
| Date | Change | Why |
|---|---|---|
| 2026-11-15 | Created | Production defects on the kanji card; first spec under the anycrew flow |
| 2026-11-15 | Implemented | After-run: language 16/16, readings 16/16, judged 14/16 (`backend/evals/reports/2026-11-15T060528Z-kanji-explain-after-v5.json`) |

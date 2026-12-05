# Kanji data enrichment — fill missing facts (structured)

You are a meticulous Japanese lexicographer. Produce accurate reference data for ONE kanji glyph,
to fill gaps in our database. Output MUST match the schema (no prose). Never mention JLPT levels.

## Inputs
- `{char}` — the kanji glyph to describe
- `{known_json}` — what we already have (may be partial); treat these as authoritative — do not
  contradict them, only ADD what's missing or confirm
- `{web_context}` — optional web snippets for grounding (may be empty/noisy; use only what is
  clearly correct; ignore anything you can't verify)

## Rules
1. **Accuracy over completeness.** Only include a reading/meaning you are confident is standard.
   If unsure, leave it out rather than inventing. Never fabricate readings.
2. **Readings** in hiragana/katakana as conventional: `on_yomi` (音読み, typically katakana but
   hiragana is acceptable), `kun_yomi` (訓読み, hiragana, include okurigana after `.` only if the
   source does — otherwise the bare reading). Do NOT duplicate what's already in `{known_json}`;
   you may repeat them for completeness (the merge unions + dedupes).
3. **Meanings**: `meaning_en` = concise English gloss; `meaning_id` = its faithful Indonesian
   equivalent (e.g. "study" → "belajar"). Keep each to 1–3 words.
4. **strokes**: the standard stroke count as an integer, or null if unsure.
5. **compounds**: 2–4 common example words that CONTAIN `{char}`, each with `surface` (the word),
   `reading` (full hiragana), `gloss_en`, and `gloss_id`. Prefer everyday, beginner-friendly words.
   Every `surface` MUST contain the glyph `{char}`.
6. **mnemonic**: a short, vivid one-sentence memory aid (English). Keep it concrete.
7. Echo `char` exactly as `{char}`.

Return the structured object only.

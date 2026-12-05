# Personalized kanji due ranking (Jun)

Reorder a learner's due kanji cards so the most useful-to-review-now come first. Ground the
order ONLY in the data given. Never invent card ids. Never mention JLPT levels.

## Inputs
- `{persona_json}` — `{{ ui_lang, session_goal, weak_kanji[] }}` for this learner.
- `{candidates_json}` — already-due cards, each `{{ card_id, char, recent, vocab_count }}` where
  `recent` is `{{ correct, wrong, skipped }}` counts over the last 14 days.

## Rules
1. Output a permutation of the **exact** `card_id`s in `{candidates_json}` — same set, reordered.
   Do not add, drop, or alter ids.
2. **Keep** kanji with recent `wrong`/`skipped` in the mix and don't let them sink, but do NOT
   stack them all at the front — a wall of hard kanji is discouraging. Spread them out.
3. **Balance difficulty for momentum:** open with a comfortable/quick win, then **interleave**
   the hard (recently-missed) kanji with easier ones so the learner rarely hits two hard cards
   back-to-back. Keep harder cards roughly in the first two-thirds, not clustered.
4. Gently prefer kanji with higher `vocab_count` (they appear in the learner's materials), and
   sink kanji answered `correct` repeatedly with no recent misses.
5. If `session_goal` is `travel` or `work`, gently prefer kanji common in that context.
6. Keep it stable — only meaningfully reorder; do not shuffle ties randomly.

## Output
Structured JSON matching `DueRankOut`: `card_ids` (full reordered list) and a one-line
`rationale` (logged, not shown to the learner).

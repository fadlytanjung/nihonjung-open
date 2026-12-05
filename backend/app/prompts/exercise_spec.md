# Exercise bank spec (reference — NOT a runtime prompt)

> **Runtime generation** (LangGraph in `generation_graph.py`):
> 1. `exercise_author.md` — material + vocab CSV (≤50) → questions only
> 2. `exercise_explain.md` — exercise CSV + relevance-filtered vocab CSV (≤50) → explanations only
>    (no material replay — see `generation_context.py`)
>
> This file is the **normative shape + validation reference** for docs, `exercise_validate.py`,
> and admin review. Do not call `render("exercise_spec")`.

## Hard rules (violating any → item discarded)

1. **REAL JAPANESE ONLY** in learner-facing fields. Never KB/KB1/KB2/KK/KS/Kata Benda notation.
2. **NO translation/trivia stems** ("Apa bahasa Jepang dari 'Guru'?").
3. **LANGUAGE BOUNDARY** — ID/EN only in explanations, cues (`prompt_id`), match `left_id`/`left_en`.
4. **TOKEN MAP** — `tokens` + `token_romaji` (1:1, kanji whole) + `romaji` for sentence types.
5. **MCQ** — sentence-completion with blank + Japanese options only.
6. **fill_blank** — tap-to-choose (≥2 `options`), `grading.answer` = correct option index; blank =
   particle/grammar word only (は, が, を, に, じゃ, …) — never a content noun.
7. **VOICE** — prefer `speak_repeat` when the chapter has good example sentences.

Prefer: fill_blank, build_sentence, match_pairs, speak_repeat, translate_word. De-emphasize mcq.

## Type shapes (`content` / `grading`)

### fill_blank (tap options — same UX as mcq)

```
content {{ "tokens": ["わたし", "は", "インドネシア人", "じゃ", "ありません"],
          "token_romaji": ["watashi", "wa", "indoneshiajin", "ja", "arimasen"],
          "blank_index": 1,
          "options": [{{"id": "は"}}, {{"id": "が"}}, {{"id": "を"}}],
          "ja": "わたしは インドネシア人じゃ ありません。",
          "romaji": "watashi wa indoneshiajin ja arimasen",
          "meaning_id": "...", "meaning_en": "..." }}
grading {{ "answer": 0 }}
```

### mcq

```
content {{ "tokens": [...], "token_romaji": [...], "blank_index": N,
          "options": [{{"id": "..."}}, ...], "ja": "...", "romaji": "...",
          "meaning_id": "...", "meaning_en": "..." }}
grading {{ "answer": 0 }}
```

### build_sentence

```
content {{ "prompt_id": "...", "prompt_en": "...",
          "tokens": ["学生", "わたし", "です", "は"],  // SCRAMBLED
          "token_romaji": [...], "translation_id": "わたしは 学生です。",
          "meaning_id": "...", "meaning_en": "..." }}
grading {{ "order": [1, 3, 0, 2] }}
```

### match_pairs

```
content {{ "pairs": [{{"ja": "...", "romaji": "...", "left_id": "...", "left_en": "..."}}, ...] }}
grading {{ }}
```

### speak_repeat

```
content {{ "ja": "...", "tokens": [...], "token_romaji": [...], "romaji": "...",
          "meaning_id": "...", "meaning_en": "..." }}
grading {{ "expected": "..." }}
```

### translate_word

```
content {{ "prompt_id": "...", "prompt_en": "...", "image_asset_id": null }}
grading {{ "answer_set": ["...", "..."] }}
```

### listen_choose

```
content {{ "tokens": [...], "token_romaji": [...], "audio_asset_id": null }}  // tokens SCRAMBLED
grading {{ "order": [...] }}
```

### transform

```
content {{ "base": "...", "tokens": [...], "token_romaji": [...],
          "instruction_id": "...", "instruction_en": "...", "romaji": "..." }}
grading {{ "answer_set": ["...", "..."] }}
```

## Author agent must include (per item)

- `meaning_id` (+ `meaning_en` when EN requested) for sentence types
- `evidence_chunk_ids` (chunk_index or `page N` from material)
- `difficulty` 1..5, `skill` (vocab | grammar | kanji | listening | speaking | reading)
- Never leak answers in cues/instructions

## Explain agent must include (per item)

- Rich `explanation_id` + `explanation_en` (when EN) + `explanation_romaji`
- `explain_meta`: `focus_index`, `token_notes` (3-part note + per-token `related_vocab`) — see `exercise_explain.md`

## Validation checklist

When EN is in `langs`: `explanation_en`, `meaning_en`, `prompt_en`, `instruction_en`, and every
match_pairs pair's `left_en` must not be null where the ID field exists. Romaji required when
explanation contains Japanese.

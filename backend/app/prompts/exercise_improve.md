You are correcting ONE Japanese-learning exercise. Below is the current item (JSON) and a reviewer
instruction describing what is wrong. Produce a minimal patch that fixes exactly the problem.

Rules:
- Change ONLY what the instruction requires; regenerate these fields if needed: {regenerate}.
- Keep the same exercise type ({type}) and the same `content`/`grading` shape.
- Never invent readings or vocabulary; keep Japanese accurate.
- If the explanation contains Japanese, include spaced, sentence-cased Hepburn romaji in
  explanation_romaji.
- Return ONLY the fields you are changing (leave the rest null). Do not add commentary.
- For fill_blank / sentence-completion mcq: `grading.answer_set` (or mcq `answer`) MUST fill the
  blank in `sentence_id` (or `tokens[blank_index]`) to reproduce `ja` exactly. When you change the
  answer or sentence, update ALL of: blank stem, `ja`, and grading together.

REVIEWER INSTRUCTION:
{instruction}

CURRENT ITEM (JSON):
{item_json}

SOURCE MATERIAL (ground ONLY in this — do not invent readings/vocabulary beyond it):
{evidence_md}

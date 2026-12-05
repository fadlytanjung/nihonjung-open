"""Compact generation context — keep LLM prompts small (doc 39).

Author step: chapter material + CSV vocab/examples (≤50 each, lesson-scoped).
Explain step: compact exercise lines + relevance-filtered vocab CSV only — **no material replay**.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from app.models import Example, Vocab
from app.schemas.exercise import GeneratedExerciseAuthor

# Pool size fetched from DB before relevance trim (explain step).
_VOCAB_POOL = 200
_EXAMPLE_POOL = 100
# Caps passed to each LLM call.
MAX_VOCAB = 50
MAX_EXAMPLES = 50

_JA = re.compile(r"[぀-ゟ゠-ヿ㐀-䶿一-鿿]")


@dataclass(frozen=True)
class VocabPack:
    vocab: tuple[dict[str, str | None], ...]
    examples: tuple[dict[str, str | None], ...]


def _vocab_row(v: Vocab) -> dict[str, str | None]:
    return {
        "surface": v.surface,
        "reading": v.reading or "",
        "gloss_id": v.gloss_id,
        "gloss_en": v.gloss_en,
    }


def _example_row(e: Example) -> dict[str, str | None]:
    return {
        "ja": e.ja,
        "gloss_id": e.gloss_id,
        "gloss_en": e.gloss_en,
        "kanji_char": e.kanji_char,
    }


async def load_vocab_pool(chapter_no: int | None) -> VocabPack:
    if chapter_no is None:
        return VocabPack((), ())
    from app.db.session import session_scope
    from app.repositories.content_repo import ContentRepo

    async with session_scope() as s:
        repo = ContentRepo(s)
        vocab = await repo.vocab_for_lesson(chapter_no, limit=_VOCAB_POOL)
        examples = await repo.examples_for_lesson(chapter_no, limit=_EXAMPLE_POOL)
    return VocabPack(
        tuple(_vocab_row(v) for v in vocab),
        tuple(_example_row(e) for e in examples),
    )


def vocab_pack_for_author(pack: VocabPack) -> VocabPack:
    """First N lesson rows — no draft yet."""
    return VocabPack(pack.vocab[:MAX_VOCAB], pack.examples[:MAX_EXAMPLES])


def _collect_strings(value: Any, out: list[str]) -> None:
    if isinstance(value, str):
        out.append(value)
    elif isinstance(value, dict):
        for v in value.values():
            _collect_strings(v, out)
    elif isinstance(value, (list, tuple)):
        for v in value:
            _collect_strings(v, out)


def exercise_text_blob(ex: GeneratedExerciseAuthor) -> str:
    c = ex.content or {}
    parts: list[str] = []
    for k in ("ja", "base", "prompt_id", "prompt_en", "translation_id", "sentence_id", "meaning_id"):
        if c.get(k):
            parts.append(str(c[k]))
    _collect_strings(c.get("tokens"), parts)
    _collect_strings(c.get("options"), parts)
    _collect_strings(c.get("pairs"), parts)
    return "".join(parts)


def exercise_token_set(draft: list[GeneratedExerciseAuthor]) -> set[str]:
    tokens: set[str] = set()
    for ex in draft:
        c = ex.content or {}
        for tok in c.get("tokens") or []:
            if isinstance(tok, str) and tok and tok != "___":
                tokens.add(tok)
        for key in ("ja", "base", "translation_id"):
            v = c.get(key)
            if isinstance(v, str):
                tokens.add(v)
    return tokens


def _kanji_in_text(text: str) -> set[str]:
    return {ch for ch in text if _JA.match(ch)}


def _score_vocab(row: dict[str, str | None], blob: str, tokens: set[str]) -> int:
    surface = row.get("surface") or ""
    reading = row.get("reading") or ""
    score = 0
    if surface in blob:
        score += 12
    if surface in tokens:
        score += 10
    if reading and reading in blob:
        score += 6
    for ch in surface:
        if ch in blob:
            score += 1
    return score


def _score_example(row: dict[str, str | None], blob: str, kanji: set[str]) -> int:
    ja = row.get("ja") or ""
    score = 0
    if ja and ja in blob:
        score += 15
    kc = row.get("kanji_char") or ""
    if kc and kc in kanji:
        score += 8
    for ch in _kanji_in_text(ja):
        if ch in blob:
            score += 1
    return score


def vocab_pack_for_explain(
    pack: VocabPack, draft: list[GeneratedExerciseAuthor],
) -> VocabPack:
    """Rank chapter vocab/examples by overlap with authored exercises; cap at MAX_*."""
    if not draft:
        return vocab_pack_for_author(pack)
    blob = "".join(exercise_text_blob(ex) for ex in draft)
    tokens = exercise_token_set(draft)
    kanji = _kanji_in_text(blob)

    vocab_ranked = sorted(
        pack.vocab,
        key=lambda r: (_score_vocab(r, blob, tokens), r.get("surface") or ""),
        reverse=True,
    )
    ex_ranked = sorted(
        pack.examples,
        key=lambda r: (_score_example(r, blob, kanji), r.get("ja") or ""),
        reverse=True,
    )
    # Keep lesson order as tie-breaker when nothing overlaps (score 0 for all).
    if vocab_ranked and _score_vocab(vocab_ranked[0], blob, tokens) == 0:
        vocab_ranked = list(pack.vocab[:MAX_VOCAB])
    if ex_ranked and _score_example(ex_ranked[0], blob, kanji) == 0:
        ex_ranked = list(pack.examples[:MAX_EXAMPLES])

    return VocabPack(
        tuple(vocab_ranked[:MAX_VOCAB]),
        tuple(ex_ranked[:MAX_EXAMPLES]),
    )


def format_vocab_csv(pack: VocabPack) -> str:
    lines = ["# vocab|surface|reading|gloss_id|gloss_en"]
    for i, v in enumerate(pack.vocab, 1):
        lines.append("|".join([
            str(i),
            v.get("surface") or "",
            v.get("reading") or "",
            (v.get("gloss_id") or "").replace("|", "/"),
            (v.get("gloss_en") or "").replace("|", "/"),
        ]))
    lines.append("# examples|ja|gloss_id|gloss_en")
    for i, e in enumerate(pack.examples, 1):
        lines.append("|".join([
            str(i),
            (e.get("ja") or "").replace("|", "/"),
            (e.get("gloss_id") or "").replace("|", "/"),
            (e.get("gloss_en") or "").replace("|", "/"),
        ]))
    if len(lines) == 2:
        return "(no chapter vocab rows — use exercise tokens only)"
    return "\n".join(lines)


def _answer_part(ex: GeneratedExerciseAuthor) -> str:
    c = ex.content or {}
    g = ex.grading or {}
    if isinstance(g.get("answer"), int) and c.get("options"):
        opts = [o.get("id") if isinstance(o, dict) else str(o) for o in c["options"]]
        idx = g["answer"]
        return opts[idx] if 0 <= idx < len(opts) else str(idx)
    if g.get("answer_set"):
        return "/".join(str(x) for x in g["answer_set"])
    if g.get("expected"):
        return str(g["expected"])
    if g.get("order") and c.get("tokens"):
        order = g["order"]
        toks = c["tokens"]
        try:
            return "".join(toks[i] for i in order)
        except (IndexError, TypeError):
            return ",".join(str(i) for i in order)
    type_name = ex.type.value if hasattr(ex.type, "value") else str(ex.type)
    if type_name == "match_pairs":
        pairs = c.get("pairs") or []
        return f"{len(pairs)}pairs"
    return ""


def compact_exercise_line(i: int, ex: GeneratedExerciseAuthor) -> str:
    """One pipe-separated row: idx|type|question|answer|extra."""
    c = ex.content or {}
    t = ex.type.value if hasattr(ex.type, "value") else str(ex.type)
    ans = _answer_part(ex)
    extra: list[str] = []

    if tokens := c.get("tokens"):
        question = ",".join(str(x) for x in tokens)
        if c.get("blank_index") is not None:
            extra.append(f"blank={c['blank_index']}")
    elif c.get("ja"):
        question = str(c["ja"])
    elif c.get("prompt_id"):
        question = str(c["prompt_id"])
    elif c.get("base"):
        question = str(c["base"])
    elif c.get("pairs"):
        pairs = c["pairs"]
        question = ";".join(
            f"{p.get('ja', '')}:{p.get('left_id', '')}" for p in pairs[:4] if isinstance(p, dict)
        )
        if len(pairs) > 4:
            extra.append(f"+{len(pairs) - 4}")
    else:
        question = ""

    if c.get("meaning_id"):
        extra.append(f"mean={(c['meaning_id'] or '')[:80]}")
    if c.get("options"):
        opts = [
            str(o.get("id") or "") if isinstance(o, dict) else str(o) for o in c["options"]
        ]
        extra.append("opt=" + ",".join(opts))

    q = question.replace("|", "/")
    a = ans.replace("|", "/")
    tail = ";".join(extra) if extra else ""
    return f"{i}|{t}|{q}|{a}|{tail}"


def format_exercises_csv(draft: list[GeneratedExerciseAuthor]) -> str:
    if not draft:
        return "(none)"
    header = "# idx|type|question|answer|extra"
    return header + "\n" + "\n".join(compact_exercise_line(i, ex) for i, ex in enumerate(draft))


def pack_to_state(pack: VocabPack) -> dict[str, list[dict[str, str | None]]]:
    return {"vocab": list(pack.vocab), "examples": list(pack.examples)}


def pack_from_state(raw: dict[str, Any] | None) -> VocabPack:
    if not raw:
        return VocabPack((), ())
    return VocabPack(
        tuple(raw.get("vocab") or []),
        tuple(raw.get("examples") or []),
    )

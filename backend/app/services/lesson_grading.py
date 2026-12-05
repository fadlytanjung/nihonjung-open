"""Server-side, per-type answer grading for the Lessons bank (doc 42 §4).

The **cost guarantee**: grading is a pure DB/normalized-string compare (and STT kana-normalize for
speak) — **never an LLM call**. Pure functions over `(exercise, answer, spoken_text)`, unit-tested
without a DB. Returns `(correct, expected)` where `expected` is the revealed answer for the result
banner (only surfaced AFTER answering)."""
from __future__ import annotations

import difflib
from typing import Any

from app.models.learning import Exercise
from app.utils.japanese import normalize_reading

# A spoken answer passes when its kana-normalized transcript is at least this similar to the
# expected reading (Duolingo-style: you don't have to be letter-perfect to clear a speak item).
SPEAK_PASS_RATIO = 0.8


def _norm(s: Any) -> str:
    return normalize_reading(str(s)) if s is not None else ""


def _answer_set(grading: dict[str, Any]) -> list[str]:
    if isinstance(grading.get("answer_set"), list):
        return [str(a) for a in grading["answer_set"]]
    if grading.get("answer") is not None:
        return [str(grading["answer"])]
    return []


def _accepted_orders(grading: dict[str, Any]) -> list[list]:
    if isinstance(grading.get("orders"), list) and grading["orders"]:
        return [list(o) for o in grading["orders"] if isinstance(o, list)]
    if isinstance(grading.get("order"), list):
        return [list(grading["order"])]
    return []


def _options(content: dict[str, Any]) -> list:
    opts = content.get("options")
    return opts if isinstance(opts, list) else []


def _as_list(value: Any) -> list:
    return value if isinstance(value, list) else []


def _option_label(opt: Any) -> Any:
    return opt.get("id") if isinstance(opt, dict) else opt


def grade(
    exercise: Exercise, answer: Any, spoken_text: str | None = None
) -> tuple[bool, Any]:
    """Grade one submission. `answer` is the type-specific payload from `AnswerIn.answer`."""
    type_ = exercise.type
    content: dict[str, Any] = exercise.content or {}
    grading: dict[str, Any] = exercise.grading or {}
    a = answer if isinstance(answer, dict) else {}

    if type_ == "mcq":
        opts = _options(content)
        key = grading.get("answer")
        correct_idx = key if isinstance(key, int) else next(
            (i for i, o in enumerate(opts) if _option_label(o) == key), None
        )
        # accept {index} or {option_id} (the JA label) or a bare int
        if "index" in a:
            chosen_idx = a.get("index")
        elif "option_id" in a:
            chosen_idx = next(
                (i for i, o in enumerate(opts) if _option_label(o) == a.get("option_id")), None
            )
        elif isinstance(answer, int):
            chosen_idx = answer
        else:
            chosen_idx = None
        ok = chosen_idx is not None and chosen_idx == correct_idx
        expected = {
            "index": correct_idx,
            "option": _option_label(opts[correct_idx]) if isinstance(correct_idx, int)
            and 0 <= correct_idx < len(opts) else None,
            "ja": content.get("ja"),
            "romaji": content.get("romaji"),
        }
        return ok, expected

    if type_ == "fill_blank":
        opts = _options(content)
        if opts and grading.get("answer") is not None:
            key = grading.get("answer")
            correct_idx = key if isinstance(key, int) else next(
                (i for i, o in enumerate(opts) if _option_label(o) == key), None
            )
            if "index" in a:
                chosen_idx = a.get("index")
            elif "option_id" in a:
                chosen_idx = next(
                    (i for i, o in enumerate(opts) if _option_label(o) == a.get("option_id")), None
                )
            elif isinstance(answer, int):
                chosen_idx = answer
            else:
                chosen_idx = None
            ok = chosen_idx is not None and chosen_idx == correct_idx
            blank_tok = None
            bi = content.get("blank_index")
            if isinstance(bi, int) and 0 <= bi < len(_as_list(content.get("tokens"))):
                blank_tok = _as_list(content.get("tokens"))[bi]
            return ok, {
                "index": correct_idx,
                "option": _option_label(opts[correct_idx]) if isinstance(correct_idx, int)
                and 0 <= correct_idx < len(opts) else blank_tok,
                "answer_set": _answer_set(grading) or (
                    [_option_label(opts[correct_idx])] if isinstance(correct_idx, int)
                    and 0 <= correct_idx < len(opts) else []
                ),
                "ja": content.get("ja"),
                "romaji": content.get("romaji"),
            }
        text = a.get("text") if "text" in a else (answer if isinstance(answer, str) else "")
        accepted = _answer_set(grading)
        ok = bool(text) and _norm(text) in {_norm(x) for x in accepted}
        return ok, {"answer_set": accepted, "ja": content.get("ja"), "romaji": content.get("romaji")}

    if type_ in ("transform", "translate_word"):
        text = a.get("text") if "text" in a else (answer if isinstance(answer, str) else "")
        accepted = _answer_set(grading)
        ok = bool(text) and _norm(text) in {_norm(x) for x in accepted}
        return ok, {"answer_set": accepted, "ja": content.get("ja"), "romaji": content.get("romaji")}

    if type_ in ("build_sentence", "listen_choose"):
        sub_order = a.get("order") if "order" in a else (answer if isinstance(answer, list) else None)
        orders = _accepted_orders(grading)
        tokens = _as_list(content.get("tokens"))
        ok = False
        if isinstance(sub_order, list) and orders:
            for acc in orders:
                if sub_order == acc:
                    ok = True
                    break
                # tolerate index↔token mismatch: map an index order to its token strings
                if tokens and all(isinstance(i, int) and 0 <= i < len(tokens) for i in acc):
                    if [str(t) for t in sub_order] == [str(tokens[i]) for i in acc]:
                        ok = True
                        break
        return ok, {
            "order": orders[0] if orders else None,
            "translation_id": content.get("translation_id"),
            "tokens": tokens,
        }

    if type_ == "match_pairs":
        pairs = _as_list(content.get("pairs"))
        correct_map: dict[str, str] = {}
        key_aliases: dict[str, str] = {}  # display label (left_en) → canonical left_id
        for p in pairs:
            if not isinstance(p, dict):
                continue
            left_id = p.get("left_id") or p.get("left")
            ja = p.get("ja")
            if not left_id or ja is None:
                continue
            lid = str(left_id)
            correct_map[lid] = str(ja)
            key_aliases[lid] = lid
            if p.get("left_en"):
                key_aliases[str(p["left_en"])] = lid
        sub_pairs_raw = a.get("pairs")
        sub_pairs = sub_pairs_raw if isinstance(sub_pairs_raw, dict) else {}
        normalized = {
            key_aliases.get(str(k), str(k)): str(v) for k, v in sub_pairs.items()
        }
        ok = bool(correct_map) and len(normalized) == len(correct_map) and all(
            normalized.get(left) == ja for left, ja in correct_map.items()
        )
        return ok, {"pairs": correct_map}

    if type_ == "speak_repeat":
        spoken = spoken_text if spoken_text is not None else a.get("spoken_text", "")
        expected_set: list[str] = [str(grading["expected"])] if grading.get("expected") else []
        expected_set += _answer_set(grading)
        expected_set = expected_set or [str(content.get("ja", ""))]
        ns = _norm(spoken)
        # ≥80% similar to any accepted reading (kana-normalized) — lenient like Duolingo's speak.
        best = max(
            (difflib.SequenceMatcher(None, ns, _norm(x)).ratio() for x in expected_set), default=0.0
        )
        ok = bool(ns) and best >= SPEAK_PASS_RATIO
        return ok, {"expected": expected_set[0] if expected_set else None, "ja": content.get("ja"),
                    "romaji": content.get("romaji"), "ratio": round(best, 2)}

    return False, None

"""Generated-exercise validation gate (doc 39 §4).

Pure checks run before persisting an LLM-authored item: per-type shape, a well-formed answer key,
and the romaji-required-when-JA rule (doc 38 §5.2). Returns a list of error strings (empty = valid);
the generation service drops invalid items and logs them on the run."""
from __future__ import annotations

import random
import re
from typing import Any

from app.models.enums import ExerciseType

# any hiragana / katakana / CJK ideograph → "contains Japanese"
_JA = re.compile(r"[぀-ゟ゠-ヿ㐀-䶿一-鿿]")

# A blank marker in a sentence-completion stem: underscores, or an (empty) half/full-width paren,
# or a full-width underscore/placeholder glyph. mcq + fill_blank stems are "Japanese with a blank".
_BLANK = re.compile(r"_{2,}|＿+|（[\s　]*）|\([\s　]*\)|〇|◯|□")

# Grammar-notation placeholders that must NEVER reach a learner-facing Japanese field (rule 1):
# "KB1"/"KB2"/"KK"/"KS" digit forms, "KB(" notation, or a standalone KB/KK/KS token. These are
# pure-ASCII patterns, so they cannot false-positive on real (non-ASCII) Japanese text.
_PLACEHOLDER = re.compile(r"K[BKS]\d|K[BKS]\s*\(|(?<![A-Za-z])K[BKS](?![A-Za-z])")

# LLM meta-blurbs that describe the exercise type instead of teaching (rule 2 extension).
_META_INSTRUCTION = re.compile(
    r"(?i)(vocabulary matching|match the\b.+?\bto their|these are common\b|reading materials"
    r"|common nouns for|cocokkan kata\b.+?\b(dengan|ke)|pilih pasangan|select the correct)",
)


def has_japanese(text: str | None) -> bool:
    return bool(text and _JA.search(text))


def _is_meta_instruction_text(text: str | None) -> bool:
    """True when text reads like an exercise rubric, not a teaching note."""
    if not text or not text.strip():
        return False
    t = text.strip()
    if _META_INSTRUCTION.search(t):
        return True
    if not has_japanese(t) and len(t) > 48:
        lower = t.lower()
        if any(k in lower for k in ("match the", "choose the", "select the", "translate the")):
            return True
    return False


def _is_quoted_foreign_sentence(text: str | None) -> bool:
    """Reject `"English sentence"` wrappers the model sometimes puts in JA/gloss fields."""
    if not text:
        return False
    t = text.strip()
    if len(t) < 8:
        return False
    if (t.startswith('"') and t.endswith('"')) or (t.startswith("'") and t.endswith("'")):
        inner = t[1:-1].strip()
        return len(inner) > 5 and not has_japanese(inner)
    return False


def _opts(content: dict[str, Any]) -> list:
    opts = content.get("options")
    return opts if isinstance(opts, list) else []


def _collect_strings(value: Any, out: list[str]) -> None:
    """Flatten every string leaf in a nested value (for placeholder scanning)."""
    if isinstance(value, str):
        out.append(value)
    elif isinstance(value, dict):
        for v in value.values():
            _collect_strings(v, out)
    elif isinstance(value, (list, tuple)):
        for v in value:
            _collect_strings(v, out)


def _learner_facing_ja(type_: str, content: dict[str, Any]) -> list[str]:
    """The fields a learner reads/answers in Japanese, per type (where placeholders are forbidden).

    Deliberately excludes Indonesian/English cues (prompt_id, left_id, instruction_id) and romaji,
    so the placeholder gate only inspects target-language strings."""
    out: list[str] = []
    if type_ == ExerciseType.mcq:
        for k in ("sentence_id", "stem", "ja", "stem_id", "tokens"):
            _collect_strings(content.get(k), out)
        for o in _opts(content):
            _collect_strings(o.get("id") if isinstance(o, dict) else o, out)
    elif type_ == ExerciseType.fill_blank:
        _collect_strings(content.get("ja"), out)
        _collect_strings(content.get("sentence_id"), out)
        _collect_strings(content.get("tokens"), out)
        for o in _opts(content):
            _collect_strings(o.get("id") if isinstance(o, dict) else o, out)
    elif type_ in (ExerciseType.build_sentence, ExerciseType.listen_choose):
        _collect_strings(content.get("tokens"), out)
        _collect_strings(content.get("translation_id"), out)
    elif type_ == ExerciseType.match_pairs:
        for p in content.get("pairs") or []:
            if isinstance(p, dict):
                _collect_strings(p.get("ja"), out)
                _collect_strings(p.get("reading"), out)
    elif type_ == ExerciseType.speak_repeat:
        _collect_strings(content.get("ja"), out)
    elif type_ == ExerciseType.transform:
        _collect_strings(content.get("base"), out)
    return [s for s in out if s]


def _mcq_stem(content: dict[str, Any]) -> str:
    """The mcq sentence-completion stem (first non-empty candidate field)."""
    for k in ("sentence_id", "stem", "ja", "stem_id"):
        v = content.get(k)
        if isinstance(v, str) and v.strip():
            return v
    return ""


# For the blank-reconstruction check: drop spaces + punctuation/parens so the filled stem can be
# compared to `ja` regardless of spacing/parens around the blank.
_STRIP_RE = re.compile(r"[\s　()（）。、，．・!?！？…〜～「」『』【】［］]")


def _strip(s: str | None) -> str:
    return _STRIP_RE.sub("", s or "")


def _blank_reconstructs(sentence: str, ja: str | None, answers: list[str]) -> bool:
    """True if filling the blank in `sentence` with SOME answer reproduces `ja` (space/punct-
    insensitive). Returns True (skip) when unverifiable — no `ja`, no blank, or no answers. Catches
    the malformed-blank bug (e.g. 'がくせい (____) です' answered by 'です' → 'がくせいですです' ≠ ja)."""
    if not ja or not sentence or not answers or not _BLANK.search(sentence):
        return True
    target = _strip(ja)
    return any(_strip(_BLANK.sub(str(a), sentence, count=1)) == target for a in answers)


def _validate_mcq(content: dict[str, Any], grading: dict[str, Any]) -> list[str]:
    """Sentence-completion mcq. New shape tiles the sentence (`tokens`+`blank_index`+`options`); the
    legacy shape used a `sentence_id` string with a blank marker. Both reject translation/meta stems
    and require the correct option to reconstruct `ja`."""
    errs: list[str] = []
    opts = _opts(content)
    if len(opts) < 2:
        errs.append("mcq needs ≥2 options")
    ans = grading.get("answer")
    correct_label: str | None = None
    if isinstance(ans, int):
        if not (0 <= ans < len(opts)):
            errs.append("mcq answer index out of range")
        elif opts:
            o = opts[ans]
            correct_label = o.get("id") if isinstance(o, dict) else o
    elif isinstance(ans, str):
        labels = [o.get("id") if isinstance(o, dict) else o for o in opts]
        if ans not in labels:
            errs.append("mcq answer not among options")
        else:
            correct_label = ans
    else:
        errs.append("mcq missing answer")

    tokens = content.get("tokens")
    if isinstance(tokens, list) and tokens:
        bi = content.get("blank_index")
        tr = content.get("token_romaji")
        if not isinstance(bi, int) or not (0 <= bi < len(tokens)):
            errs.append("mcq blank_index out of range")
        elif correct_label is not None and str(tokens[bi]) != str(correct_label):
            errs.append("mcq tokens[blank_index] must equal the correct option")
        if isinstance(tr, list) and len(tr) != len(tokens):
            errs.append("mcq token_romaji must align 1:1 with tokens")
        ja = content.get("ja")
        if ja and _strip("".join(str(t) for t in tokens)) != _strip(ja):
            errs.append("mcq tokens do not reconstruct `ja`")
        return errs

    # legacy string shape: a JA sentence with a blank marker
    stem = _mcq_stem(content)
    if not has_japanese(stem):
        errs.append("mcq stem must be a Japanese sentence (translation/meta MCQs forbidden)")
    elif not _BLANK.search(stem):
        errs.append("mcq stem must contain a blank marker (sentence-completion only)")
    if correct_label and not _blank_reconstructs(stem, content.get("ja"), [correct_label]):
        errs.append("mcq blank does not reconstruct `ja` when filled with the correct option")
    return errs


def _validate_fill_blank(
    content: dict[str, Any], answers: list[str], grading: dict[str, Any] | None = None,
) -> list[str]:
    """Validate token-map fill_blank (tap options) or legacy typed `sentence_id` shape."""
    errs: list[str] = []
    tokens = content.get("tokens")
    if isinstance(tokens, list) and tokens:
        bi = content.get("blank_index")
        tr = content.get("token_romaji")
        opts = _opts(content)
        if not isinstance(bi, int) or not (0 <= bi < len(tokens)):
            errs.append("fill_blank blank_index out of range")
        elif opts:
            if len(opts) < 2:
                errs.append("fill_blank needs ≥2 tap options")
            ans = grading.get("answer") if grading else None
            correct_label = None
            if isinstance(ans, int) and 0 <= ans < len(opts):
                o = opts[ans]
                correct_label = o.get("id") if isinstance(o, dict) else o
            elif answers:
                correct_label = answers[0]
            if correct_label and str(tokens[bi]) != str(correct_label):
                errs.append("fill_blank options[answer] must equal tokens[blank_index]")
        elif answers and str(tokens[bi]) not in answers:
            errs.append("fill_blank tokens[blank_index] not in grading.answer_set")
        if isinstance(tr, list) and len(tr) != len(tokens):
            errs.append("fill_blank token_romaji must align 1:1 with tokens")
        ja = content.get("ja")
        if ja and _strip("".join(str(t) for t in tokens)) != _strip(ja):
            errs.append("fill_blank tokens do not reconstruct `ja`")
        if not opts:
            errs.append("fill_blank with token map must include tap options (no typing)")
        return errs
    # legacy string shape
    if not _blank_reconstructs(content.get("sentence_id") or "", content.get("ja"), answers):
        errs.append("fill_blank blank does not reconstruct `ja` when filled with an answer")
    return errs


def validate_exercise(
    type_: str,
    content: dict[str, Any],
    grading: dict[str, Any],
    *,
    explanation_id: str | None = None,
    explanation_en: str | None = None,
    explanation_romaji: str | None = None,
) -> list[str]:
    errs: list[str] = []
    if not isinstance(content, dict) or not isinstance(grading, dict):
        return ["content and grading must be objects"]

    if type_ == ExerciseType.mcq:
        errs.extend(_validate_mcq(content, grading))

    elif type_ == ExerciseType.match_pairs:
        errs.extend(_validate_match_pairs(content))

    elif type_ in (ExerciseType.build_sentence, ExerciseType.listen_choose):
        tokens = content.get("tokens")
        if not isinstance(tokens, list) or len(tokens) < 2:
            errs.append(f"{type_} needs ≥2 tokens")
        order = grading.get("order") or (grading.get("orders") or [None])[0]
        if not isinstance(order, list) or not order:
            errs.append(f"{type_} needs a grading.order")
        elif isinstance(tokens, list) and not set(order).issubset(set(range(len(tokens)))) \
                and not set(map(str, order)).issubset({str(t) for t in tokens}):
            errs.append(f"{type_} order does not reference the tokens")
        if type_ == ExerciseType.listen_choose and not content.get("audio_asset_id"):
            errs.append("listen_choose requires audio")

    elif type_ in (
        ExerciseType.translate_word, ExerciseType.fill_blank, ExerciseType.transform,
    ):
        ans_set = grading.get("answer_set") or (
            [grading["answer"]] if grading.get("answer") is not None and not isinstance(
                grading.get("answer"), int
            ) else []
        )
        if type_ == ExerciseType.fill_blank and _opts(content) and isinstance(grading.get("answer"), int):
            pass
        elif not ans_set and type_ != ExerciseType.fill_blank:
            errs.append(f"{type_} needs grading.answer/answer_set")
        elif type_ == ExerciseType.fill_blank and not ans_set and grading.get("answer") is None:
            errs.append("fill_blank needs grading.answer or grading.answer_set")
        if type_ == ExerciseType.fill_blank:
            errs.extend(_validate_fill_blank(content, [str(a) for a in ans_set], grading))

    elif type_ == ExerciseType.speak_repeat:
        if not has_japanese(content.get("ja")):
            errs.append("speak_repeat needs a Japanese `ja` phrase")
        if not (grading.get("expected") or grading.get("answer_set")):
            errs.append("speak_repeat needs an expected reading")
    else:
        errs.append(f"unknown exercise type: {type_}")

    # rule 1 gate: no grammar-notation placeholders (KB/KK/KS) in any learner-facing JA field. The
    # source uses these as shorthand; the model must substitute real chapter vocabulary instead.
    for s in _learner_facing_ja(type_, content):
        if _PLACEHOLDER.search(s):
            errs.append(
                "learner-facing field contains a grammar placeholder "
                "(KB/KB1/KB2/KK/KS) — must be real Japanese"
            )
            break

    # romaji mandatory whenever the explanation contains Japanese (doc 38 §5.2)
    if (has_japanese(explanation_id) or has_japanese(explanation_en)) and not explanation_romaji:
        errs.append("explanation contains Japanese but explanation_romaji is empty")

    for field, label in (
        (explanation_id, "explanation_id"),
        (explanation_en, "explanation_en"),
    ):
        if field and _is_meta_instruction_text(field):
            errs.append(
                f"{label} is exercise-type meta blurb — teach with 「Japanese」 and a grammar rule"
            )
        if field and _is_quoted_foreign_sentence(field):
            errs.append(f"{label} must not be a quoted foreign sentence")

    return errs


def _validate_match_pairs(content: dict[str, Any]) -> list[str]:
    pairs = content.get("pairs")
    if not isinstance(pairs, list) or len(pairs) < 2:
        return ["match_pairs needs ≥2 pairs"]
    errs: list[str] = []
    seen_ja: set[str] = set()
    seen_left: set[str] = set()
    for i, p in enumerate(pairs):
        if not isinstance(p, dict):
            errs.append(f"match_pairs pair {i} invalid")
            continue
        ja = str(p.get("ja") or "").strip()
        left = str(p.get("left_id") or "").strip()
        if not has_japanese(ja):
            errs.append(f"match_pairs pair {i}.ja must be real Japanese")
        if _is_quoted_foreign_sentence(ja) or _is_quoted_foreign_sentence(left):
            errs.append(f"match_pairs pair {i} uses quoted foreign text — use bare JA/gloss")
        if not left:
            errs.append(f"match_pairs pair {i}.left_id required")
        elif _is_meta_instruction_text(left) or (len(left) > 48 and not has_japanese(left)):
            errs.append(f"match_pairs pair {i}.left_id must be a short gloss, not meta text")
        if ja in seen_ja:
            errs.append("match_pairs duplicate ja")
        if left in seen_left:
            errs.append("match_pairs duplicate left_id")
        seen_ja.add(ja)
        seen_left.add(left)
    instr = content.get("instruction_id")
    if instr and _is_meta_instruction_text(str(instr)):
        errs.append("match_pairs must not include instruction_id meta — UI has a fixed label")
    return errs


def _sync_blank_ja(content: dict[str, Any], answers: list[str]) -> dict[str, Any]:
    """Derive `ja` from the filled blank when sentence/tokens and answers disagree (improve repair)."""
    out = dict(content)
    if not answers:
        return out
    answer = str(answers[0])

    tokens = out.get("tokens")
    if isinstance(tokens, list) and tokens:
        bi = out.get("blank_index")
        if isinstance(bi, int) and 0 <= bi < len(tokens):
            toks = [str(t) for t in tokens]
            if str(toks[bi]) not in answers:
                toks[bi] = answer
                out["tokens"] = toks
            out["ja"] = "".join(toks)
        return out

    sentence = out.get("sentence_id") or ""
    if sentence and _BLANK.search(sentence):
        out["ja"] = _BLANK.sub(answer, sentence, count=1)
    return out


def repair_improved_item(
    type_: str, content: dict[str, Any], grading: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Normalize a merged improve patch so blank/answer/ja stay aligned (doc 41 §3.2)."""
    content = dict(content or {})
    grading = dict(grading or {})
    if type_ not in (ExerciseType.fill_blank, ExerciseType.mcq):
        return content, grading

    ans_set = grading.get("answer_set") or []
    if not ans_set and isinstance(grading.get("answer"), int) and _opts(content):
        ans = grading["answer"]
        opts = _opts(content)
        if 0 <= ans < len(opts):
            o = opts[ans]
            ans_set = [o.get("id") if isinstance(o, dict) else o]
    elif not ans_set and isinstance(grading.get("answer"), str):
        ans_set = [grading["answer"]]
    answers = [str(a) for a in ans_set] if ans_set else []
    if not answers:
        return content, grading

    tokens = content.get("tokens")
    ja = content.get("ja")
    if isinstance(tokens, list) and tokens:
        bi = content.get("blank_index")
        if isinstance(bi, int) and 0 <= bi < len(tokens):
            if str(tokens[bi]) not in answers or (ja and _strip("".join(str(t) for t in tokens)) != _strip(ja)):
                content = _sync_blank_ja(content, answers)
    else:
        sentence = content.get("sentence_id") or _mcq_stem(content) if type_ == ExerciseType.mcq else content.get("sentence_id") or ""
        if sentence and _BLANK.search(sentence) and not _blank_reconstructs(sentence, ja, answers):
            content = _sync_blank_ja(content, answers)
    return content, grading


def scramble_word_bank(content: dict[str, Any], grading: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Shuffle tile storage order when the LLM left tokens in sentence order (grading.order identity).

    The learner UI shuffles the word bank again at render time; this keeps stored content + order
    non-trivial for admin review and listen_choose audio alignment."""
    tokens = content.get("tokens")
    if not isinstance(tokens, list) or len(tokens) < 2:
        return content, grading
    order = grading.get("order")
    if not isinstance(order, list) or len(order) != len(tokens):
        return content, grading
    if order != list(range(len(tokens))):
        return content, grading
    perm = list(range(len(tokens)))
    random.shuffle(perm)
    while len(tokens) >= 3 and perm == list(range(len(tokens))):
        random.shuffle(perm)
    new_content = {**content, "tokens": [tokens[i] for i in perm]}
    romaji = content.get("token_romaji")
    if isinstance(romaji, list) and len(romaji) == len(tokens):
        new_content["token_romaji"] = [romaji[i] for i in perm]
    new_order = [perm.index(i) for i in order]
    return new_content, {**grading, "order": new_order}

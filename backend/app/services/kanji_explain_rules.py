"""The deterministic half of kanji explain (spec 001, doc 31 §7).

The model writes the lesson; this module owns everything that is a fact and decides whether
the lesson may be shown:

* `reading_hint` / `speak_text` — built from the kanji row, never from the model.
* `compounds_for_prompt` — hands the model one gloss per compound, in the learner's language.
* `repair_draft` — fixes what code can fix without judgement (library readings and glosses,
  examples that do not use the kanji).
* `check_draft` — names what is still wrong; an empty list means the lesson may be shown.

Pure functions, no I/O: unit-tested in `tests/kanji/test_explain_rules.py` and reused by the
eval metrics, so the gate and the measurement agree on what "correct" means.
"""
import re
from collections.abc import Iterable, Sequence
from typing import Any

from app.schemas.kanji import KanjiExplainDraft, SampleWordOut
from app.utils.japanese import to_hiragana
from app.utils.lang_detect import detect_lang, foreign_sentences

MIN_GUIDE_CHARS = 200
MAX_HINT_READINGS = 4

_OKURIGANA_MARKS = re.compile(r"[.\-‐‑–—〜～・\s]")
_KANA = re.compile(r"^[ぁ-ゖァ-ヺー]+$")
_JLPT = re.compile(r"\bJLPT\b|\bN[1-5]\b")
_PROSE_FIELDS = ("meaning_summary", "mnemonic", "reading_guide", "usage_notes")
_REQUIRED_FIELDS = ("headline", "meaning_summary", "mnemonic", "reading_guide")


def clean_reading(reading: str) -> str:
    """A dictionary reading as a learner reads and hears it: `まる.い` → `まるい`, `ひと-` → `ひと`."""
    return _OKURIGANA_MARKS.sub("", reading or "")


def _clean_unique(readings: Iterable[str]) -> list[str]:
    out: list[str] = []
    for r in readings:
        c = clean_reading(r)
        if c and c not in out:
            out.append(c)
    return out[:MAX_HINT_READINGS]


def reading_hint(on_yomi: Sequence[str], kun_yomi: Sequence[str]) -> str:
    """`訓 ひと · 音 ジン, ニン`. A side with no readings is omitted; no readings → empty string."""
    parts = []
    if kun := _clean_unique(kun_yomi):
        parts.append("訓 " + ", ".join(kun))
    if on := _clean_unique(on_yomi):
        parts.append("音 " + ", ".join(on))
    return " · ".join(parts)


def speak_text(on_yomi: Sequence[str], kun_yomi: Sequence[str]) -> str:
    """The card's primary reading in hiragana (first kun, else first on) — what the speaker
    button says. Same rule as `SrsService._primary_reading`, so card and lesson agree."""
    for readings in (kun_yomi, on_yomi):
        if cleaned := _clean_unique(readings):
            return to_hiragana(cleaned[0])
    return ""


def _gloss(v: Any, lang: str) -> str | None:
    return ((v.gloss_id if lang == "id" else v.gloss_en) or "").strip() or None


def _other(lang: str) -> str:
    return "en" if lang == "id" else "id"


def compounds_for_prompt(vocab: Sequence[Any], ui_lang: str) -> list[dict[str, str]]:
    """One gloss per compound, in `ui_lang`. When the library only has the other language the
    text is passed under an explicit `translate_gloss_from_<lang>` key, so the model can never
    mistake it for a gloss it may copy."""
    other = _other(ui_lang)
    rows: list[dict[str, str]] = []
    for v in vocab:
        row = {"surface": v.surface, "reading": v.reading}
        if g := _gloss(v, ui_lang):
            row["gloss"] = g
        elif g := _gloss(v, other):
            row[f"translate_gloss_from_{other}"] = g
        rows.append(row)
    return rows


def _library(vocab: Sequence[Any]) -> dict[str, list[Any]]:
    by_surface: dict[str, list[Any]] = {}
    for v in vocab:
        by_surface.setdefault(v.surface, []).append(v)
    return by_surface


def repair_draft(
    draft: KanjiExplainDraft, *, char: str, ui_lang: str, vocab: Sequence[Any]
) -> KanjiExplainDraft:
    """Fix what needs no judgement. Words and sentences that do not use the kanji are dropped;
    a word the library knows gets the library's reading and, when it has one, its gloss."""
    lib = _library(vocab)
    words: list[SampleWordOut] = []
    for w in draft.sample_words:
        surface, reading = w.surface.strip(), clean_reading(w.reading)
        if char not in surface or not _KANA.match(reading):
            continue
        update: dict[str, str] = {"surface": surface, "reading": reading, "gloss": w.gloss.strip()}
        if rows := lib.get(surface):
            if reading not in {r.reading for r in rows}:
                update["reading"] = rows[0].reading
                update["romaji"] = ""  # described the wrong reading; the client derives it
            row = next((r for r in rows if r.reading == update["reading"]), rows[0])
            if g := _gloss(row, ui_lang):
                update["gloss"] = g
        words.append(w.model_copy(update=update))
    sentences = [s for s in draft.sample_sentences if char in s.ja]
    return draft.model_copy(update={"sample_words": words, "sample_sentences": sentences})


def check_draft(
    draft: KanjiExplainDraft | None, *, char: str, ui_lang: str, vocab: Sequence[Any]
) -> list[str]:
    """What is wrong with the lesson, in words the model can act on. Empty → show it."""
    if draft is None:
        return ["the reply was not a parseable lesson"]
    other = _other(ui_lang)
    problems: list[str] = []

    for name in _REQUIRED_FIELDS:
        if not (getattr(draft, name) or "").strip():
            problems.append(f"{name} is empty")
    if 0 < len(draft.reading_guide.strip()) < MIN_GUIDE_CHARS:
        problems.append(f"reading_guide is shorter than {MIN_GUIDE_CHARS} characters")
    if not draft.sample_words:
        problems.append(f"there is no usable sample word containing {char} with a kana reading")
    if not draft.sample_sentences:
        problems.append(f"there is no sample sentence that uses {char}")

    for name in _PROSE_FIELDS:
        text = getattr(draft, name) or ""
        if detect_lang(text) == other:
            problems.append(f"{name} is written in '{other}' but must be in '{ui_lang}'")
        elif foreign := foreign_sentences(text, ui_lang):
            problems.append(f"{name} mixes languages — rewrite in '{ui_lang}': {foreign[0][:80]!r}")

    lib = _library(vocab)
    for w in draft.sample_words:
        if not (w.gloss or "").strip():
            problems.append(f"sample word {w.surface} has no gloss")
            continue
        for row in lib.get(w.surface, []):
            wrong, right = _gloss(row, other), _gloss(row, ui_lang)
            if wrong and w.gloss.strip().lower() == wrong.lower() != (right or "").lower():
                problems.append(f"the gloss of {w.surface} ({w.gloss!r}) is '{other}', translate it to '{ui_lang}'")
                break
    for s in draft.sample_sentences:
        if not (s.gloss or "").strip() or not (s.furigana or "").strip():
            problems.append(f"sample sentence {s.ja!r} needs furigana and a gloss")
        elif detect_lang(s.gloss, min_hits=1) == other:
            problems.append(f"the gloss of {s.ja!r} is '{other}' but must be '{ui_lang}'")

    everything = " ".join(
        [draft.headline, *(getattr(draft, n) or "" for n in _PROSE_FIELDS)]
        + [w.gloss for w in draft.sample_words]
        + [s.gloss for s in draft.sample_sentences]
    )
    if _JLPT.search(everything):
        problems.append("it mentions a JLPT level; never mention JLPT, N5 or N4")
    return problems

"""Eval metrics for kanji explain — docs/15-testing.md §4.2.

Two families:

* **Deterministic** metrics are pure functions of the `Trace`. They cost nothing and never
  flake, and they cover everything that is a matter of fact: was a lesson delivered, is every
  required section present, do the readings match the database, did the other language leak
  in. They score 1.0 or 0.0 and their threshold is 1.0.
* **Judged** metrics ask a model to apply the rubric in the dataset, for what is a matter of
  degree: is the lesson a good lesson. Advisory; read the reason before believing the verdict.
"""

from __future__ import annotations

import re
from collections.abc import Iterator

from deepeval.metrics import GEval
from deepeval.models import DeepEvalBaseLLM
from deepeval.test_case import LLMTestCase, SingleTurnParams

from app.utils.japanese import normalize_reading
from app.utils.lang_detect import detect_lang, foreign_sentences
from evals.base import DeterministicMetric
from evals.harness import Trace

_KANA = re.compile(r"^[ぁ-ゖァ-ヺー]+$")
_JLPT = re.compile(r"\bJLPT\b|\bN[1-5]\b")
_HINT_PART = re.compile(r"^(音|訓)\s*(.+)$")


def _norm(reading: str) -> str:
    """Compare readings the way the SRS check does, ignoring okurigana marks (まる.い)."""
    return normalize_reading(reading.replace(".", "").replace("-", ""))


class Delivered(DeterministicMetric):
    """AC-001-1: the learner got a lesson at all."""

    label = "delivered"

    def failures(self) -> Iterator[str]:
        if self.trace.output is None:
            yield f"no lesson returned: {self.trace.error}"


class Complete(DeterministicMetric):
    """AC-001-2: every section the Explain tab renders has content."""

    label = "complete"

    def failures(self) -> Iterator[str]:
        o = self.trace.output
        if o is None:
            yield "no lesson"
            return
        for name in ("headline", "meaning_summary", "mnemonic", "reading_guide", "reading_hint", "speak_text"):
            if not (getattr(o, name) or "").strip():
                yield f"{name} is empty"
        if len(o.reading_guide or "") < 200:
            yield f"reading_guide is too short to teach anything ({len(o.reading_guide or '')} chars)"
        if not o.sample_words:
            yield "no sample words"
        if not o.sample_sentences:
            yield "no sample sentences"
        for w in o.sample_words:
            if not (w.reading.strip() and w.gloss.strip() and w.romaji.strip()):
                yield f"sample word {w.surface} is missing reading, romaji or gloss"
        for s in o.sample_sentences:
            if not (s.gloss.strip() and (s.furigana or "").strip() and s.romaji.strip()):
                yield f"sample sentence {s.ja} is missing furigana, romaji or gloss"


class Language(DeterministicMetric):
    """AC-001-3/4: learner-facing text is in `ui_lang`, and material glosses do not leak."""

    label = "language"

    def failures(self) -> Iterator[str]:
        o = self.trace.output
        if o is None:
            yield "no lesson"
            return
        lang = self.trace.golden.ui_lang
        other = "en" if lang == "id" else "id"
        for name in ("meaning_summary", "mnemonic", "reading_guide", "usage_notes", "explanation"):
            text = getattr(o, name) or ""
            if detect_lang(text) == other:
                yield f"{name} is written in {other}, expected {lang}"
                continue
            for s in foreign_sentences(text, lang):
                yield f"{name} mixes languages: {s[:70]!r} is {other}"
        for s in o.sample_sentences:
            if detect_lang(s.gloss, min_hits=1) == other:
                yield f"sentence gloss {s.gloss!r} is {other}, expected {lang}"
        # The exact leak seen in production: the gloss of the *other* language column is copied
        # verbatim ("Populer" in an English lesson).
        leaks = {}
        for c in self.trace.golden.facts.compounds:
            wrong, right = (c.gloss_id, c.gloss_en) if lang == "en" else (c.gloss_en, c.gloss_id)
            if wrong and wrong.strip().lower() != (right or "").strip().lower():
                leaks[wrong.strip().lower()] = c.surface
        for w in o.sample_words:
            if w.gloss.strip().lower() in leaks:
                yield f"word gloss {w.gloss!r} for {w.surface} is the {other} material gloss"


class Readings(DeterministicMetric):
    """AC-001-5/6: readings shown and spoken come from the database, never from the model."""

    label = "readings"

    def failures(self) -> Iterator[str]:
        o = self.trace.output
        if o is None:
            yield "no lesson"
            return
        f = self.trace.golden.facts
        known = {_norm(r) for r in (*f.on_yomi, *f.kun_yomi)}
        compounds = {c.surface: _norm(c.reading) for c in f.compounds}

        if "(" in o.reading_hint or "…" in o.reading_hint:
            yield f"reading_hint is not the plain 訓/音 line: {o.reading_hint!r}"
        for part in (p.strip() for p in o.reading_hint.split("·")):
            m = _HINT_PART.match(part)
            if not m:
                yield f"reading_hint part {part!r} has no 訓/音 label"
                continue
            for r in re.split(r"[,、]\s*", m.group(2)):
                if r.strip() and _norm(r) not in known:
                    yield f"reading_hint shows {r!r}, which is not a database reading"

        spoken = o.speak_text.strip()
        if not _KANA.match(spoken):
            yield f"speak_text {spoken!r} is not pure kana"
        elif known and _norm(spoken) not in known | set(compounds.values()):
            yield f"speak_text {spoken!r} is not a database reading of {f.char}"

        for w in o.sample_words:
            if f.char not in w.surface:
                yield f"sample word {w.surface} does not contain {f.char}"
            if not _KANA.match(w.reading.strip()):
                yield f"sample word {w.surface} reading {w.reading!r} is not kana"
            elif w.surface in compounds and _norm(w.reading) != compounds[w.surface]:
                # A surface can have two library readings (七人); accept any of them.
                alts = {_norm(c.reading) for c in f.compounds if c.surface == w.surface}
                if _norm(w.reading) not in alts:
                    yield f"sample word {w.surface} reading {w.reading!r} differs from the library"
        for s in o.sample_sentences:
            if f.char not in s.ja:
                yield f"sample sentence {s.ja!r} does not use {f.char}"


class Presentation(DeterministicMetric):
    """AC-001-7 and the product rule: spaced romaji, and never a JLPT level."""

    label = "presentation"

    def failures(self) -> Iterator[str]:
        o = self.trace.output
        if o is None:
            yield "no lesson"
            return
        if _JLPT.search(self.trace.text):
            yield "mentions a JLPT level"
        for s in o.sample_sentences:
            if len(s.furigana or "") > 6 and " " not in s.romaji.strip():
                yield f"sentence romaji is a run-on: {s.romaji!r}"


DETERMINISTIC = (Delivered, Complete, Language, Readings, Presentation)


def lesson_quality(trace: Trace, judge: DeepEvalBaseLLM) -> GEval:
    rubric = trace.golden.rubric
    return GEval(
        name="lesson_quality",
        criteria=rubric.criteria,
        evaluation_params=[SingleTurnParams.INPUT, SingleTurnParams.ACTUAL_OUTPUT],
        model=judge,
        threshold=rubric.threshold,
        async_mode=False,
    )


def as_test_case(trace: Trace) -> LLMTestCase:
    f = trace.golden.facts
    return LLMTestCase(
        input=(
            f"Interface language: {trace.golden.ui_lang}. Teach the kanji {f.char} "
            f"(on: {', '.join(f.on_yomi) or 'none'}; kun: {', '.join(f.kun_yomi) or 'none'}; "
            f"meaning: {f.meaning_en or f.meaning_id})."
        ),
        actual_output=trace.text,
    )

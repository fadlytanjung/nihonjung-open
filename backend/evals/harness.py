"""Runs one golden through the real `KanjiExplainService` and returns a `Trace`.

Real model, fake everything else: the content library, the quota ledger and the cache are
in-memory fakes fed from the dataset, so no database is touched and each case is isolated.
What comes back is everything a metric may assert on — the lesson, what would have been
cached, what would have been written back into the shared library, the token usage and the
error if the call failed. A failed call is a result, not an exception: "the learner saw no
explanation" is exactly what this suite exists to count.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

from app.schemas.kanji import KanjiExplainOut
from app.services.kanji_explain_service import KanjiExplainService
from evals.goldens import Golden

EVAL_UID = uuid.UUID("00000000-0000-0000-0000-00000000e7a1")


@dataclass
class Trace:
    golden: Golden
    output: KanjiExplainOut | None = None
    error: str | None = None
    latency_s: float = 0.0
    tokens: tuple[int, int] = (0, 0)
    cached_payload: dict | None = None
    persisted_words: list[Any] = field(default_factory=list)
    persisted_sentences: list[Any] = field(default_factory=list)

    def dump(self) -> dict:
        return self.output.model_dump(mode="json") if self.output else {"error": self.error}

    @property
    def text(self) -> str:
        """The lesson as a learner reads it — what a judge scores."""
        o = self.output
        if o is None:
            return f"(no lesson — {self.error})"
        words = "\n".join(f"- {w.surface} ({w.reading}, {w.romaji}): {w.gloss}" for w in o.sample_words)
        sents = "\n".join(f"- {s.ja} / {s.furigana} / {s.romaji}: {s.gloss}" for s in o.sample_sentences)
        return (
            f"{o.headline}\n{o.meaning_summary}\n\nMnemonic: {o.mnemonic}\n\n"
            f"Readings ({o.reading_hint}): {o.reading_guide}\n"
            f"{o.usage_notes or ''}\n\nSample words:\n{words}\n\nSample sentences:\n{sents}\n"
            f"{o.explanation or ''}"
        )


class _FakeContent:
    def __init__(self, golden: Golden, trace: Trace) -> None:
        f = golden.facts
        self._kanji = SimpleNamespace(
            char=f.char, on_yomi=list(f.on_yomi), kun_yomi=list(f.kun_yomi),
            meaning_id=f.meaning_id, meaning_en=f.meaning_en, mnemonic=f.mnemonic,
            strokes=f.strokes,
        )
        self._vocab = [SimpleNamespace(**c.__dict__) for c in f.compounds]
        self._trace = trace

    async def get_kanji(self, char: str):
        return self._kanji if char == self._kanji.char else None

    async def vocab_for_kanji(self, char: str, *, limit: int = 5):
        return self._vocab[:limit]

    async def add_explain_examples(self, char, *, sample_words, sample_sentences, ui_lang) -> None:
        self._trace.persisted_words = list(sample_words)
        self._trace.persisted_sentences = list(sample_sentences)


class _FakeQuota:
    def __init__(self, trace: Trace) -> None:
        self._trace = trace

    async def pre_check(self, user_id, kind) -> dict:
        return {}

    async def record_tokens(self, user_id, input_tokens, output_tokens, **_: Any) -> None:
        self._trace.tokens = (input_tokens, output_tokens)


class _FakeCache:
    def __init__(self, trace: Trace) -> None:
        self._trace = trace

    async def get(self, user_id, key):
        return None  # always cold: the eval measures generation, not the cache

    async def put(self, user_id, key, payload, ttl_seconds) -> None:
        self._trace.cached_payload = payload


async def run(golden: Golden) -> Trace:
    trace = Trace(golden=golden)
    service = KanjiExplainService(
        _FakeContent(golden, trace),  # type: ignore[arg-type]
        _FakeQuota(trace),  # type: ignore[arg-type]
        _FakeCache(trace),  # type: ignore[arg-type]
    )
    started = time.monotonic()
    try:
        trace.output = await service.explain(EVAL_UID, golden.facts.char, ui_lang=golden.ui_lang)
    except Exception as exc:  # noqa: BLE001 — a failed lesson is a result to score, not a crash
        trace.error = f"{type(exc).__name__}: {exc}"[:400]
    trace.latency_s = time.monotonic() - started
    return trace

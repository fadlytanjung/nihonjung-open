"""Deterministic tests for the personalized session warm-up (doc 47 §3) — no DB, no network.

The corpus repo and the LLM are faked, so we exercise the real `build_warm_context` logic:
candidate pooling, the thin-corpus short-circuit, and parsing the curated `WarmupOut`.
"""
from types import SimpleNamespace

from app.schemas.tutor import WarmupOut
from app.services import tutor_warmup as tw


def _vocab(surface, reading="", gloss_en="", lesson=1):
    return SimpleNamespace(surface=surface, reading=reading, gloss_en=gloss_en, gloss_id=gloss_en, lesson=lesson)


class _FakeRepo:
    """Stands in for ContentRepo: returns a fixed vocab bank per lesson."""

    def __init__(self, by_lesson):
        self._by_lesson = by_lesson

    async def vocab_for_lesson(self, lesson, *, limit=80):
        return self._by_lesson.get(lesson, [])


class _FakeStructured:
    def __init__(self, parsed):
        self._parsed = parsed

    async def ainvoke(self, _prompt):
        return {"parsed": self._parsed, "raw": None}


async def test_build_warm_context_curates_from_corpus(monkeypatch):
    bank = {
        1: [_vocab("食べ物", "たべもの", "food"), _vocab("公園", "こうえん", "park")],
        2: [_vocab("会社", "かいしゃ", "company"), _vocab("辞書", "じしょ", "dictionary")],
        3: [_vocab("部屋", "へや", "room"), _vocab("靴下", "くつした", "socks")],
    }
    monkeypatch.setattr(tw, "ContentRepo", lambda _s: _FakeRepo(bank))
    monkeypatch.setattr(tw, "_MIN_CANDIDATES", 4)
    curated = WarmupOut(
        target_vocab=["公園", "食べ物", "部屋"], examples=["公園に いきます。"],
        grammar_focus=["〜に いきます"], theme="your neighborhood",
    )
    monkeypatch.setattr(tw.LLMProvider, "structured", classmethod(lambda cls, schema, **kw: _FakeStructured(curated)))

    captured: dict = {}
    real_render = tw.render
    monkeypatch.setattr(tw, "render", lambda name, **kw: captured.update(kw) or real_render(name, **kw))

    warm, usage = await tw.build_warm_context(
        object(), SimpleNamespace(), level="beginner", ui_lang="en", lesson=None,
        recent_lines=["わたしは ブディです。"], weak=["particle_wa"],
    )

    assert warm is not None and warm.target_vocab == ["公園", "食べ物", "部屋"]
    assert warm.examples and warm.grammar_focus
    # the prompt was fed real corpus candidates + the freshness/weak signals
    assert "食べ物 — たべもの — food" in captured["candidates"]
    assert "particle_wa" in captured["weak"] and "ブディ" in captured["recent"]


async def test_build_warm_context_skips_when_corpus_thin(monkeypatch):
    """A nearly-empty corpus isn't worth an LLM call — return None so the caller keeps the heuristic."""
    monkeypatch.setattr(tw, "ContentRepo", lambda _s: _FakeRepo({1: [_vocab("猫", "ねこ", "cat")]}))

    def _boom(cls, schema, **kw):
        raise AssertionError("must not call the LLM for a thin corpus")

    monkeypatch.setattr(tw.LLMProvider, "structured", classmethod(_boom))

    warm, usage = await tw.build_warm_context(
        object(), SimpleNamespace(), level="beginner", ui_lang="en", lesson=None,
        recent_lines=[], weak=[],
    )
    assert warm is None and usage == [0, 0]

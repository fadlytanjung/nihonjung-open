"""Tutor agent graph: fast-path gate, clause streaming, side-channel shape (docs 47/48)."""
import pytest

from app.schemas.tutor import Correction, Scaffold, TutorSide
from app.services import tutor_graph as tg


def test_constraints_differ_by_level():
    assert tg.constraints_for("beginner") != tg.constraints_for("confident")
    assert "slowly" in tg.constraints_for("beginner").lower()  # beginner is the gentlest register
    assert "n4" in tg.constraints_for("confident").lower()  # even 'confident' is hard-capped at N4


def test_clause_cut():
    assert tg._clause_cut("おはよう。あと") == len("おはよう。")
    assert tg._clause_cut("まだ続く") is None
    assert tg._clause_cut("はい、") is None  # soft comma below min clause length → wait for more


def test_understand_fast_path_vs_grounded():
    out = tg._node_understand({"pending_text": "おはよう！元気？", "lesson": 3})
    assert out["needs_grounding"] is False and out["intent"] == "chitchat"

    out = tg._node_understand({"pending_text": "what does このページ mean in my lesson", "lesson": 3})
    assert out["needs_grounding"] is True and out["intent"] == "ask_grounded"

    # grounded phrasing but no lesson attached → still fast path (no materials to ground in)
    out = tg._node_understand({"pending_text": "in my book it says...", "lesson": None})
    assert out["needs_grounding"] is False


def test_needs_grounding_routing():
    assert tg._needs_grounding({"needs_grounding": True}) == "yes"
    assert tg._needs_grounding({}) == "no"


def test_help_hint_fires_only_on_mostly_foreign_turns():
    # A "how do you say / I wanna say" reach (mostly English) → force the teach (mode B) hint.
    assert tg._help_hint('I wanna say, "Yes, of course."', "en", skip_side=False)
    assert tg._help_hint("私は、I wanna say I just lying on the bed.", "en", skip_side=False)
    # Ordinary Japanese answer → no hint (don't nag mode B on a normal turn).
    assert tg._help_hint("はい、そうですね。", "en", skip_side=False) == ""
    assert tg._help_hint("マレーシアに すんでいます。", "en", skip_side=False) == ""
    # The greeting turn never gets the hint (its seed is a Japanese instruction).
    assert tg._help_hint("anything at all", "en", skip_side=True) == ""


def test_chunk_text_handles_str_and_list_content():
    """Gemini streaming can deliver `content` as a str OR a list of parts (regression: a list
    once raised TypeError mid-stream — only the live test caught it)."""
    from types import SimpleNamespace

    assert tg._chunk_text(SimpleNamespace(content="おはよう")) == "おはよう"
    assert tg._chunk_text(SimpleNamespace(content=["お", "は", "よう"])) == "おはよう"
    assert tg._chunk_text(SimpleNamespace(content=[{"type": "text", "text": "げん"}, {"text": "き"}])) == "げんき"
    assert tg._chunk_text(SimpleNamespace(content=None)) == ""


class _Chunk:
    def __init__(self, c: str):
        self.content = c


class _FakeChat:
    """Streams a reply in token-sized pieces so clause-splitting is exercised."""

    async def astream(self, _prompt):
        for piece in ["おは", "よう！", "元気", "？"]:
            yield _Chunk(piece)


class _FakeStructured:
    async def ainvoke(self, _prompt):
        return {
            "parsed": TutorSide(
                corrections=[Correction(original="行く です", fixed="行きます", note="drop です", tag="verb_form")],
                scaffold=Scaffold(want="good morning", say_ja="おはようございます", romaji="ohayō gozaimasu"),
                new_vocab=["元気"], goal_met=True, too_hard=False,
            ),
            "raw": None,
        }


def _inp(**over):
    base = {
        "pending_text": "おはよ", "history": [], "level": "beginner", "ui_lang": "en",
        "scenario_id": "combini", "lesson": None, "warm_vocab": [], "warm_grammar": [],
        "weak_points": [], "_goal": "greet the clerk", "_skip_side": False,
    }
    base.update(over)
    return base


@pytest.mark.asyncio
async def test_respond_streams_clauses_and_side(monkeypatch):
    monkeypatch.setattr(tg.LLMProvider, "chat", classmethod(lambda cls, **kw: _FakeChat()))
    monkeypatch.setattr(tg.LLMProvider, "structured", classmethod(lambda cls, schema, **kw: _FakeStructured()))
    graph = tg.get_tutor_graph()

    clauses: list[str] = []
    side: dict | None = None
    async for mode, chunk in graph.astream(_inp(), stream_mode=["custom", "values"]):
        if mode != "custom":
            continue
        if chunk["kind"] == "clause":
            clauses.append(chunk["text"])
        elif chunk["kind"] == "side":
            side = chunk

    assert clauses == ["おはよう！", "元気？"]  # split at ！ and ？, streamed before completion
    spoken = "".join(clauses)
    assert side is not None
    assert side["scaffold"]["say_ja"] == "おはようございます"
    assert len(side["corrections"]) == 1 and side["goal_met"] is True
    # the scaffold/correction text NEVER leaks into the spoken line (doc 47 §6)
    assert "ohayō gozaimasu" not in spoken and "drop です" not in spoken
    assert side["usage"][0] > 0  # tokens metered


@pytest.mark.asyncio
async def test_greeting_skips_side_channel(monkeypatch):
    monkeypatch.setattr(tg.LLMProvider, "chat", classmethod(lambda cls, **kw: _FakeChat()))

    def _boom(cls, schema, **kw):
        raise AssertionError("side-channel must be skipped on a greeting turn")

    monkeypatch.setattr(tg.LLMProvider, "structured", classmethod(_boom))
    graph = tg.get_tutor_graph()

    side: dict | None = None
    async for mode, chunk in graph.astream(_inp(_skip_side=True), stream_mode=["custom", "values"]):
        if mode == "custom" and chunk["kind"] == "side":
            side = chunk
    assert side is not None
    assert side["corrections"] == [] and side["scaffold"] is None

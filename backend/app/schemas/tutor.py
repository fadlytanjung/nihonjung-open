"""AI Tutor DTOs + LangGraph state (F1, docs 47/48).

The realtime tutor is text-in / text-out at the agent layer: STT hands it a learner utterance, it
streams a spoken-style Japanese reply (clause-by-clause) plus a structured side-channel
(corrections, scaffold, goal_met) that the FE renders as chips — never read aloud (doc 47 §6).

`level` is an internal 3-band capability estimate (doc 47 §4) — it NEVER surfaces to the user as a
JLPT/band name (root CLAUDE.md). All graph channels are plain JSON-serializable scalars so the
checkpointer can persist a session thread without custom types.
"""
from __future__ import annotations

from typing import Literal, TypedDict

from pydantic import BaseModel, Field

Level = Literal["beginner", "developing", "confident"]
Intent = Literal["chitchat", "produce", "ask_grounded", "stuck", "meta"]


# ── wire / transcript ────────────────────────────────────────────────────────────────────────
class TurnMsg(TypedDict, total=False):
    turn_id: str
    role: Literal["learner", "tutor"]
    text: str                 # learner: what was said; tutor: the spoken Japanese (scaffold stripped)
    romaji: str | None
    ts: str                   # ISO-8601


# ── structured side-channel (doc 47 §6) — produced by `tutor_side.md` ──────────────────────────
class Correction(BaseModel):
    original: str = Field(description="What the learner said.")
    fixed: str = Field(description="The natural Japanese.")
    note: str = Field(description="One-line why, in ui_lang (a brief metalinguistic hint).")
    tag: str = Field(description="Grammar/vocab theme, e.g. particle_wa — feeds the recap.")


class Scaffold(BaseModel):
    want: str = Field(description="The intent in ui_lang, e.g. 'good morning'.")
    say_ja: str = Field(description="The Japanese to say.")
    romaji: str = Field(description="Romaji of say_ja.")


class TutorSide(BaseModel):
    """The chips the FE renders after the spoken line (never spoken)."""

    corrections: list[Correction] = Field(default_factory=list, description="0-2 gentle recasts.")
    scaffold: Scaffold | None = Field(default=None, description="At most one 'want X -> say Y' chip.")
    new_vocab: list[str] = Field(default_factory=list, description="Surfaces worth a glance.")
    goal_met: bool = Field(default=False, description="Did the learner clear the current micro-goal?")
    too_hard: bool = Field(
        default=False, description="True if the tutor's own last reply likely overshot the level."
    )
    reply_romaji: str = Field(
        default="", description="Hepburn romaji of the tutor's spoken Japanese reply (so a kana-learner can read it)."
    )
    reply_en: str = Field(
        default="", description="A short, plain English meaning of the tutor's spoken reply (for the comprehension helper)."
    )
    learner_romaji: str = Field(
        default="", description="Hepburn romaji of what the LEARNER just said (handles kanji; for the 'Did you mean' line)."
    )
    learner_en: str = Field(
        default="", description="A short, plain English meaning of what the LEARNER just said."
    )


class WarmupOut(BaseModel):
    """Personalized session warm-up (doc 47 §3) — `tutor_warmup.md`. One cheap LLM call at open
    curates fresh, level-appropriate material from the learner's OWN ingested corpus, so a fluent
    learner isn't stuck on the same starter vocab every session."""

    target_vocab: list[str] = Field(
        default_factory=list, description="10-15 surfaces to weave into THIS session — fresh, level-appropriate, copied exactly."
    )
    examples: list[str] = Field(
        default_factory=list, description="1-3 short, natural Japanese example sentences the tutor can echo or adapt."
    )
    grammar_focus: list[str] = Field(
        default_factory=list, description="1-2 simple grammar points to gently practice this session."
    )
    theme: str = Field(default="", description="One friendly, concrete conversation topic for today, in ui_lang.")


class RecapOut(BaseModel):
    """End-of-session speaking evaluation (doc 48 §8) — `tutor_recap.md`."""

    wins: list[str] = Field(default_factory=list, description="2-4 short, concrete wins, in ui_lang.")
    improve: list[str] = Field(
        default_factory=list, description="1-3 specific things to work on next, in ui_lang (grounded in the corrections)."
    )
    tip: str = Field(default="", description="One short, focused, encouraging tip for next time, in ui_lang.")


# ── capability signals (doc 47 §4.1) ───────────────────────────────────────────────────────────
class LiveSignal(TypedDict, total=False):
    turns: int          # learner turns so far this session
    ja_ratio: float     # share of the learner's words that were Japanese (vs EN/ID)
    error_rate: float   # corrections / learner turns (rolling)
    mean_len: float     # mean learner utterance length (chars) — fluency proxy
    stall_rate: float   # share of turns needing a scaffold / flagged too_hard


class Placement(TypedDict, total=False):
    self_report: Level | None   # optional onboarding self-select ("new/some/comfy")
    source: Literal["profile", "self_report", "conversational", "default"]


# ── LangGraph state (per session thread; doc 47 §3) ────────────────────────────────────────────
class TutorState(TypedDict, total=False):
    # session-constant (seeded at open) + evolving (owned by the service, doc 48)
    ui_lang: Literal["id", "en"]
    scenario_id: str | None
    lesson: int | None
    level: Level
    warm_vocab: list[str]
    warm_grammar: list[str]
    warm_examples: list[str]
    weak_points: list[str]
    plan: list[str]
    plan_idx: int
    # per-turn (set before .astream)
    pending_text: str
    history: list[TurnMsg]
    # produced by nodes
    intent: Intent
    needs_grounding: bool
    hints: list[str]

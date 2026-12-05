"""Capability detection, hysteresis, and the director plan (doc 47 §4–§5).

Pure functions — no I/O — so the adaptation logic is deterministic and unit-testable. The service
holds the running `LiveSignal` accumulators and calls these between turns.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.schemas.tutor import Level, LiveSignal, Placement

_LEVELS: list[Level] = ["beginner", "developing", "confident"]
_JA = re.compile(r"[぀-ヿ㐀-鿿々ー]")

# Director micro-goal plans, seeded per scenario (doc 47 §5).
PLANS: dict[str, list[str]] = {
    "jibun_shoukai": ["greet and give your name", "say where you're from",
                      "your work or study", "a hobby", "wrap up politely"],
    "combini": ["greet the clerk", "ask where an item is", "ask the price",
                "pay and the bag question", "thanks and leave"],
    "restaurant": ["greet and ask for a table", "ask about a dish", "order",
                   "ask for the bill", "thanks and leave"],
    "directions": ["get someone's attention", "say where you want to go",
                   "confirm the directions", "ask how long it takes", "thank them"],
    "hobbies": ["say a hobby you like", "say why you like it", "say how often you do it",
                "name a favorite (character/team/place)", "ask the tutor back"],
}

# Free talk is NOT a blank slate: a gentle "getting to know you" ladder gives the director a
# concrete next topic EVERY turn, so the tutor always has somewhere warm to go and never dead-ends
# (the greeting already covers the name, so this starts after it). Without this, free talk stalled
# right after "はじめまして" because there was no goal to pursue (doc 47 §5.1).
FREE_TALK_PLAN: list[str] = [
    "ask where they live or are from",
    "ask about their work or study",
    "ask about a hobby or what they like to do",
    "ask about a food or place they like",
    "ask how their day is going",
]


@dataclass(frozen=True)
class Profile:
    kanji_known: int
    is_new: bool


def _up(level: Level) -> Level:
    i = _LEVELS.index(level)
    return _LEVELS[min(i + 1, len(_LEVELS) - 1)]


def _down(level: Level) -> Level:
    i = _LEVELS.index(level)
    return _LEVELS[max(i - 1, 0)]


def ja_ratio(text: str) -> float:
    """Share of *letters* that are Japanese (kana/kanji) vs Latin — code-switch signal."""
    ja = sum(1 for c in text if _JA.match(c))
    latin = sum(1 for c in text if c.isascii() and c.isalpha())
    denom = ja + latin
    return (ja / denom) if denom else 0.0


def placement_from(profile: Profile, self_report: Level | None) -> Placement:
    if not profile.is_new:
        return {"source": "profile", "self_report": self_report}
    if self_report in _LEVELS:
        return {"source": "self_report", "self_report": self_report}
    return {"source": "default", "self_report": None}


def resolve_level(profile: Profile, live: LiveSignal, placement: Placement) -> Level:
    """Cold-start from profile (or self-report for a new user), then nudge from live signals (only
    after ≥3 turns so the first utterance can't whiplash the register)."""
    if profile.is_new:
        base: Level = placement.get("self_report") or "beginner"
    else:
        kk = profile.kanji_known
        base = "beginner" if kk < 60 else "developing" if kk < 250 else "confident"
    if live.get("turns", 0) >= 3:
        if live.get("ja_ratio", 0.0) > 0.7 and live.get("error_rate", 1.0) < 0.2 and live.get("mean_len", 0.0) > 12:
            base = _up(base)
        if live.get("ja_ratio", 1.0) < 0.2 or live.get("stall_rate", 0.0) > 0.5:
            base = _down(base)
    return base


def commit_level(current: Level, target: Level, pending: dict) -> tuple[Level, dict]:
    """Hysteresis: a new band must be proposed on TWO consecutive turns before it takes effect
    (doc 47 §4.1) — so one great or one rough turn never yanks the register."""
    if target == current:
        return current, {"cand": None, "n": 0}
    if pending.get("cand") == target:
        n = int(pending.get("n", 0)) + 1
        if n >= 2:
            return target, {"cand": None, "n": 0}
        return current, {"cand": target, "n": n}
    return current, {"cand": target, "n": 1}


def plan_for(scenario_id: str | None, warm_grammar: list[str] | None) -> list[str]:
    if not scenario_id or scenario_id == "free_talk":
        return list(FREE_TALK_PLAN)  # open chat still gets a gentle topic ladder (never a dead end)
    if scenario_id == "lesson_review":
        return [f"use {g}" for g in (warm_grammar or [])][:6]
    return PLANS.get(scenario_id, [])

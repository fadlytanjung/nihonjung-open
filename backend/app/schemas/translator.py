"""Voice translator DTOs + LangGraph conversation state (doc 34).

The conversation is a running, meeting-style transcript: each turn appends a `TurnRecord` to a
checkpointed `transcript`, and the translate node reads the recent turns as context. The state
is owned by the LangGraph checkpointer, keyed by `thread_id = session_id`.
"""
from __future__ import annotations

import operator
from dataclasses import dataclass
from typing import Annotated, Literal, TypedDict

from pydantic import BaseModel, Field


@dataclass(frozen=True)
class TurnLangs:
    source: str  # 'ja' | 'id' | 'en' — the language being spoken THIS turn
    target: str  # where to translate + speak


def resolve_turn(source_lang: str, ui_lang: str) -> TurnLangs:
    """Counterpart side is always Japanese; the user side is their ui_lang (id|en)."""
    if source_lang == "ja":
        return TurnLangs(source="ja", target=ui_lang if ui_lang in ("id", "en") else "en")
    src = source_lang if source_lang in ("id", "en") else (ui_lang if ui_lang in ("id", "en") else "en")
    return TurnLangs(source=src, target="ja")


class TranslationOut(BaseModel):
    """Structured output of the translate node (LLMProvider.structured)."""

    translated_text: str = Field(description="Faithful translation in the target language only.")
    romaji: str | None = Field(default=None, description="Romaji — only when the text is Japanese.")
    politeness: Literal["polite", "casual", "neutral"] = "polite"


class TurnRecord(TypedDict, total=False):
    turn_id: str
    speaker: str  # "user" | "counterpart" | … — mostly 2, more allowed
    source_lang: str
    source_text: str
    target_lang: str
    translated_text: str
    romaji: str | None
    audio_key: str | None  # GCS object holding this turn's spoken translation (for history replay)
    ts: str  # ISO-8601


class ConvState(TypedDict, total=False):
    """LangGraph state — **all channels are JSON-serializable** so the checkpointer can persist
    them without registering custom types. `TurnLangs`/`TranslationOut` are used at the edges
    (service + LLM call), never stored here."""

    # Persisted across turns by the checkpointer (the running transcript):
    transcript: Annotated[list[TurnRecord], operator.add]  # reducer = append
    # Per-invocation (this turn only) — plain scalars:
    pending_text: str
    speaker: str
    source: str  # source language for this turn
    target: str  # target language for this turn
    domain: str | None
    turn_id: str  # client-facing turn id, threaded in so the persisted record matches the WS frame
    audio_key: str | None  # stable GCS key for this turn's TTS (set by the service before synth)
    hints: list[str]
    translated_text: str
    romaji: str | None
    usage: list[int]  # [in_tok, out_tok] from the translate call, summed over attempts
    attempts: int  # model attempts this turn (1, or 2 after a corrective retry — spec 002)

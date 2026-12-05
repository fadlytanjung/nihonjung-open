"""Runs one translator case through the real translate node (`_node_translate`) — the same
function the WebSocket pipeline calls, with the shipped prompt and model. No STT, TTS, database
or checkpointer: the eval measures the interpretation, which is the model-backed step."""

from __future__ import annotations

import time
from dataclasses import dataclass

from app.services import translator_service as ts
from evals.translator_cases import TranslatorCase


@dataclass
class TranslatorTrace:
    case: TranslatorCase
    translated: str = ""
    romaji: str | None = None
    error: str | None = None
    latency_s: float = 0.0
    tokens: tuple[int, int] = (0, 0)
    attempts: int = 1

    def dump(self) -> dict:
        if self.error:
            return {"error": self.error}
        return {"translated_text": self.translated, "romaji": self.romaji, "attempts": self.attempts}


async def run(case: TranslatorCase) -> TranslatorTrace:
    trace = TranslatorTrace(case=case)
    transcript = [
        {"speaker": t["speaker"], "source_text": t["said"], "translated_text": t["meant"]}
        for t in case.context
    ]
    state = {
        "pending_text": case.text,
        "source": case.source,
        "target": case.target,
        "speaker": "user" if case.target == "ja" else "counterpart",
        "transcript": transcript,
        "hints": [],
    }
    started = time.monotonic()
    try:
        out = await ts._node_translate(state)  # type: ignore[arg-type]
        trace.translated = (out.get("translated_text") or "").strip()
        trace.romaji = out.get("romaji")
        usage = out.get("usage") or [0, 0]
        trace.tokens = (usage[0], usage[1])
        trace.attempts = int(out.get("attempts", 1))
    except Exception as exc:  # noqa: BLE001 — a failed turn is a result to score
        trace.error = f"{type(exc).__name__}: {exc}"[:400]
    trace.latency_s = time.monotonic() - started
    return trace

"""The AI Tutor agent graph (F1, doc 47).

`understand` (heuristic fast gate) -> `retrieve` (only when grounded) -> `respond` (streams clauses
to TTS via a custom stream writer, then a structured side-channel) . The graph is **pure per
invocation**: the service passes the full per-turn context in the input and owns the evolving
session state (level, plan, history, live signals — doc 48), which keeps the realtime full-duplex
loop and barge-in truncation simple and the nodes trivially testable.

Level adaptation is the prompt's job, driven by `constraints_for(level)` — re-injected EVERY turn
as concrete ceilings (the anti-drift lever, doc 47 §4.3), never the bare word "beginner".
"""
from __future__ import annotations

import difflib
import logging
import re

from langgraph.config import get_stream_writer
from langgraph.graph import END, StateGraph

from app.providers.llm import LLMProvider, usage_from_raw
from app.prompts import render
from app.schemas.tutor import Level, TurnMsg, TutorSide, TutorState
from app.services import tutor_tools as tools
from app.services.tutor_capability import ja_ratio

log = logging.getLogger(__name__)

# Below this share of Japanese letters, the learner's turn is "mostly their own language" — almost
# always a "how do you say…" / "I wanna say X" reach, which must be TAUGHT (mode B), not answered in
# Japanese as if they'd spoken it. Computed here so the help is deterministic, not the model's whim.
_HELP_JA_RATIO = 0.35

# Flush on SENTENCE enders only (Japanese 。！？ + English . ! ?) so each TTS call is a whole, natural
# sentence — synthesizing sub-clauses (splitting on commas) made consecutive bits sound stitched from
# different takes (no shared prosody). Commas are only a safety valve for a very long sentence.
_BOUNDARY = "。！？!?.…\n"
_SOFT = "、,"
_MIN_CLAUSE = 40           # don't comma-split until a sentence runs long; keeps intonation continuous
_CONTEXT_TURNS = 8

# A grounded ask is the only reason to pay for retrieval mid-turn (doc 47 §2.1). Conservative on
# purpose — the default fast path skips both `understand`'s cost and `retrieve`.
_GROUNDING_RE = re.compile(
    r"(どういう意味|意味は|意味って|意味です|教科書|レッスン|ページ|私の本|僕の本"
    r"|lesson\b|page \d|my (book|lesson|material|notes)|what does .+ mean|in (my|the) (book|lesson))",
    re.IGNORECASE,
)

_CONSTRAINTS: dict[Level, str] = {
    "beginner": (
        "- ONE short Japanese sentence only — about 6 to 10 characters — then stop.\n"
        "- Only the simplest everyday words and です / ます, present tense.\n"
        "- Do NOT use て-form chains, 〜ている, potential form (〜られる), keigo (お〜/ご〜), or rare words.\n"
        "- Speak slowly, like to someone on their very first day of Japanese."
    ),
    "developing": (
        "- One short, simple sentence (around N5). Basic words, です / ます, basic particles, 〜たい.\n"
        "- Avoid advanced grammar, keigo, and uncommon vocabulary. Keep it tiny."
    ),
    "confident": (
        "- Natural but SIMPLE Japanese, capped at about N4 — never harder than that.\n"
        "- Short sentences; common N5–N4 words and grammar only. No business keigo, no rare words."
    ),
}


def constraints_for(level: Level) -> str:
    return _CONSTRAINTS.get(level, _CONSTRAINTS["beginner"])


def _help_hint(learner_text: str, ui_lang: str, *, skip_side: bool) -> str:
    """A strong, deterministic nudge to HELP (mode B) when the learner mostly used their own
    language this turn — so "how do you say X" / "I wanna say X" reliably gets the phrase taught
    instead of the tutor just carrying on in Japanese. Empty for the greeting and for ordinary
    Japanese turns (no false trigger)."""
    if skip_side or ja_ratio(learner_text) >= _HELP_JA_RATIO:
        return ""
    return (
        f"IMPORTANT: this turn the learner mostly used {ui_lang} — they are almost certainly trying "
        f"to say something and need help. Use mode B: TEACH them the Japanese phrase they are "
        f"reaching for (say it, give the {ui_lang} meaning, invite them to try). If the message "
        f"looks mis-heard or inconsistent with what they already told you, use mode C and clarify. "
        f"Do NOT just continue in Japanese as if they had not asked."
    )


# A retry is "close enough" well below an exact match — STT itself is fuzzy (ジューシー for ジュース),
# so demanding an identical string is what made the tutor feel rigid. Compare on the bare kana/kanji
# (drop spaces + punctuation) so spacing/comma noise never reads as a different attempt.
_RETRY_SIMILAR = 0.7
_PUNCT_RE = re.compile(r"[\s、。，．!?！？.…,]")


def _similar(a: str, b: str) -> bool:
    a, b = _PUNCT_RE.sub("", a or ""), _PUNCT_RE.sub("", b or "")
    if not a or not b:
        return False
    return difflib.SequenceMatcher(None, a, b).ratio() >= _RETRY_SIMILAR


def _retry_count(history: list[TurnMsg], pending_text: str) -> int:
    """How many times in a row (including this turn) the learner has said essentially the same
    thing. 1 = a fresh attempt; >= 2 means they are re-saying a phrase the tutor just asked them to
    fix and it is STILL being treated as not-quite-right — the cue to stop repeating the identical
    correction. Counts the trailing run of near-identical learner turns (tutor turns in between are
    ignored)."""
    attempts = [m.get("text", "") for m in (history or []) if m.get("role") == "learner"]
    count = 1
    for earlier in reversed(attempts):
        if _similar(earlier, pending_text):
            count += 1
        else:
            break
    return count


def _retry_hint(history: list[TurnMsg], pending_text: str, *, skip_side: bool) -> str:
    """A strong, deterministic nudge to STOP looping the same correction. Fires once the learner has
    said almost the same thing two or more times — the rigid-tutor failure mode (doc 47): a clear
    sign their attempt is already close (or the STT keeps slipping the same way), so the friendly
    move is to accept it or change tack, never to demand the identical phrase a third time."""
    if skip_side or _retry_count(history, pending_text) < 2:
        return ""
    return (
        "IMPORTANT: the learner has now said almost the SAME thing two or more times in a row — they "
        "are retrying a phrase you asked them to fix, and it is already CLOSE (often just a tiny sound "
        "or a speech-to-text slip, e.g. ジューシー for ジュース). Do NOT give the same correction again — "
        "repeating it is discouraging and feels rigid, not like a friendly tutor. Instead do ONE of: "
        "(a) warmly ACCEPT it as good enough ('That's it — nicely done!') and move on with a NEW, simple "
        "question; or (b) if it truly matters, try a DIFFERENT tack — break the word into small parts "
        "they can echo (e.g.「ジュ・ー・ス」) or offer an easier alternative. NEVER make them repeat the same "
        "phrase a third time."
    )


def _chunk_text(chunk: object) -> str:
    """Text of a streamed LangChain chunk. Gemini may stream `content` as a str OR a list of
    content parts (str / {type,text} dicts) — both must flatten to plain text for clause-splitting."""
    content = getattr(chunk, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for p in content:
            if isinstance(p, str):
                parts.append(p)
            elif isinstance(p, dict):
                parts.append(str(p.get("text") or p.get("content") or ""))
        return "".join(parts)
    return str(content or "")


def _clause_cut(buf: str) -> int | None:
    for i, ch in enumerate(buf):
        if ch in _BOUNDARY:
            return i + 1
        if ch in _SOFT and i + 1 >= _MIN_CLAUSE:
            return i + 1
    return None


def _as_dialogue(history: list[TurnMsg]) -> str:
    if not history:
        return "(none yet)"
    lines = []
    for m in history[-_CONTEXT_TURNS:]:
        who = "Learner" if m.get("role") == "learner" else "Tutor"
        lines.append(f"{who}: {m.get('text', '')}")
    return "\n".join(lines)


# ── nodes ──────────────────────────────────────────────────────────────────────────────────────
def _node_understand(state: TutorState) -> dict:
    """Cheap heuristic gate — no LLM. Most turns are plain conversation (fast path)."""
    text = state.get("pending_text", "") or ""
    needs = bool(_GROUNDING_RE.search(text)) and state.get("lesson") is not None
    return {"intent": "ask_grounded" if needs else "chitchat", "needs_grounding": needs}


def _needs_grounding(state: TutorState) -> str:
    return "yes" if state.get("needs_grounding") else "no"


async def _node_retrieve(state: TutorState) -> dict:
    hints = await tools.rag_materials(
        state.get("pending_text", ""), lesson=state.get("lesson"), lang=state.get("ui_lang", "en")
    )
    return {"hints": hints}


async def _side_channel(state: TutorState, reply: str) -> tuple[TutorSide, list[int]]:
    prompt = render(
        "tutor_side",
        ui_lang=state.get("ui_lang", "en"),
        learner=state.get("pending_text", ""),
        reply=reply,
        goal=state.get("_goal") or "(free conversation)",
        history=_as_dialogue(list(state.get("history") or [])),
    )
    try:
        model = LLMProvider.structured(TutorSide, include_raw=True)
        result = await model.ainvoke(prompt)
        side: TutorSide = result.get("parsed") or TutorSide()
        in_t, out_t = usage_from_raw(result.get("raw"))
        return side, [in_t, out_t]
    except Exception:  # noqa: BLE001 — a missing side-channel must never break the spoken turn
        log.warning("tutor side-channel failed", exc_info=True)
        return TutorSide(), [0, 0]


async def _node_respond(state: TutorState) -> dict:
    """Stream the spoken reply clause-by-clause to TTS, then emit the structured side-channel."""
    writer = get_stream_writer()
    level: Level = state.get("level", "beginner")
    ui_lang = state.get("ui_lang", "en")
    learner_text = state.get("pending_text", "")
    history = state.get("history") or []
    skip_side = bool(state.get("_skip_side"))
    warm_vocab = ", ".join((state.get("warm_vocab") or [])[:40]) or "(none yet)"
    prompt = render(
        "tutor_respond",
        ui_lang=ui_lang,
        level=level,
        scenario=state.get("scenario_id") or "free talk",
        goal=state.get("_goal") or "just have a friendly chat",
        warm_vocab=warm_vocab,
        warm_grammar=", ".join(state.get("warm_grammar") or []) or "(none)",
        weak=", ".join(state.get("weak_points") or []) or "(none)",
        hints="\n".join(state.get("hints") or []) or "(none)",
        history=_as_dialogue(history),
        learner=learner_text,
        constraints=constraints_for(level),
        help_hint=_help_hint(learner_text, ui_lang, skip_side=skip_side),
        retry_hint=_retry_hint(history, learner_text, skip_side=skip_side),
    )
    model = LLMProvider.chat(temperature=0.6, streaming=True)
    buf, spoken = "", []
    async for chunk in model.astream(prompt):
        buf += _chunk_text(chunk)
        while (cut := _clause_cut(buf)) is not None:
            clause, buf = buf[:cut].strip(), buf[cut:]
            if clause:
                writer({"kind": "clause", "text": clause})
                spoken.append(clause)
    tail = buf.strip()
    if tail:
        writer({"kind": "clause", "text": tail})
        spoken.append(tail)
    reply = "".join(spoken)

    in_tok = max(1, len(prompt) // 4)
    out_tok = max(1, len(reply) // 3)
    if skip_side:  # greeting turn — no learner utterance to correct
        writer({"kind": "side", **TutorSide().model_dump(), "usage": [in_tok, out_tok]})
    else:
        side, side_usage = await _side_channel(state, reply)
        writer(
            {
                "kind": "side",
                **side.model_dump(),
                "usage": [in_tok + side_usage[0], out_tok + side_usage[1]],
            }
        )
    return {"hints": state.get("hints", [])}


def build_tutor_graph():
    g = StateGraph(TutorState)
    g.add_node("understand", _node_understand)
    g.add_node("retrieve", _node_retrieve)
    g.add_node("respond", _node_respond)
    g.set_entry_point("understand")
    g.add_conditional_edges("understand", _needs_grounding, {"yes": "retrieve", "no": "respond"})
    g.add_edge("retrieve", "respond")
    g.add_edge("respond", END)
    return g.compile()


_GRAPH = None


def get_tutor_graph():
    """Process-wide compiled graph. Pure per-invocation (no checkpointer) — the service owns the
    evolving session state, so the realtime loop and barge-in truncation stay simple."""
    global _GRAPH
    if _GRAPH is None:
        _GRAPH = build_tutor_graph()
    return _GRAPH

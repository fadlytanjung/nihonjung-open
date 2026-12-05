# backend/47 — Realtime AI Tutor: the conversational agent (F1)

> The **brain** of the realtime **AI Tutor** (user-facing label; route `/tutor`): a LangGraph
> agent **we own** that listens to a learner speaking a mix of Japanese / EN / ID, decides what to
> do, grounds itself in the learner's own materials, and **streams** a short, spoken-style reply
> back as it is generated. This doc is the agent (state, nodes, tools, prompts, level adaptation,
> the curriculum "director"). The realtime audio plumbing — Google STT/TTS (ADR-019), the WebSocket
> frame protocol, **barge-in**, metering — lives in its sibling
> [`48-realtime-tutor-websocket.md`](48-realtime-tutor-websocket.md).
>
> **Engine decision (2026-06, voice engine swapped 2026-10-31):** F1 is built on **our own agent +
> a plain STT/TTS pair** — Google Cloud Speech-to-Text v2 + Text-to-Speech Chirp 3 HD since
> ADR-019 (ElevenLabs before that) — *not* Gemini Live and *not* a hosted voice agent. This **supersedes the Gemini-Live engine** in
> `16-voice-websocket-speaking.md` (removed) exactly as the translator
> pipeline ([`34`](34-voice-translator-pipeline.md)) superseded [`17`](17-translator-websocket.md).
> Doc 16 is kept for history; **implement F1 from this doc + [`48`](48-realtime-tutor-websocket.md).**
> The voice provider is **STT/TTS only** — the
> conversation, teaching logic, grounding, and pacing are ours (ADR-011, ADR-015).

---

## 1. Why a custom agent (and what "realtime" must buy us)

The learner talks the way people actually talk to a tutor — half Japanese, half their own
language, trailing off when stuck ("ええと… how do I say *I'm just looking*?"). A hosted voice
agent gives us neither the **grounding** (their lesson vocab, their materials) nor the **pacing
control** we need, and it bills per minute of a black box. We want a tutor that:

| Must do | How the agent does it |
|---------|-----------------------|
| Feel like **a patient teacher**, one turn at a time (not "ask → wait → ask", but never overlapping voices) | Stream clauses to TTS as they're written; but the mic is muted while the tutor speaks (**half-duplex turn-taking**, doc 48 §5) so it never talks over itself |
| **Teach the words out loud:** when the learner code-switches or is stuck, *say* the Japanese they reached for | The `respond` prompt speaks the advice ("good evening は『こんばんは』ですよ") + invites them to try; mirrored as a `scaffold` chip (§4, §6) |
| **Encourage Japanese**, scaffold in EN/ID only when needed | Bilingual policy in the prompt keyed to `ui_lang` + detected learner level (§4, §5) |
| **Guide step by step without any UI** | A lightweight **director** holds a micro-goal plan in graph state and nudges conversationally (§5) |
| **Adapt** beginner vs. advanced | `learner_level` resolved from profile + live signal; changes register, scaffold density, speed (§4) |
| **Ground** in the learner's own corpus when they ask | Parallel RAG + lookup tools, mostly pre-warmed at session start (§3) |
| Stay **cheap** | Flash/Flash-Lite by default; tools skipped on chit-chat; context kept tiny; Pro only for an opt-in deep aside (§2, §6) |

> The agent is text-in / text-out. It never touches audio — STT hands it a transcript, and it
> hands chunked text to TTS. That separation is what lets us keep the loop fast and the parts
> swappable.

---

## 2. Shape of the graph

`app/services/tutor_graph.py` — a `StateGraph(TutorState)` compiled with the shared LangGraph
checkpointer (`app/db/checkpointer.py`; `AsyncPostgresSaver`, MemorySaver fallback — same wiring
as the translator, doc 34 §state). One **thread per session** (`thread_id = session_id`, UUIDv7),
so the running conversation and the director's plan persist and resume.

```mermaid
flowchart LR
    A[understand] --> B{needs_grounding}
    B -- yes --> C[retrieve - parallel tools]
    B -- no --> D[respond - streaming]
    C --> D
    D --> E[record]
    E --> F[END]
```

| Node | Sync/async | Model | Job |
|------|-----------|-------|-----|
| `understand` | async | Flash-Lite | Normalize the mixed-language utterance, classify intent, flag produced Japanese + likely errors, decide `needs_grounding`. One cheap structured call (or skipped — see §2.1). |
| `retrieve` | async | — (no LLM) | **Only if `needs_grounding`.** Fire the tools in parallel (`asyncio.gather`), collect hints. Most turns skip this. |
| `respond` | async | Flash | The spoken reply. **Streams** clause-by-clause to TTS via a stream writer (§6); also emits a small structured side-channel (corrections, scaffold, vocab). |
| `record` | sync | — | Append the turn to `transcript`, advance the director's plan, stash corrections for the end-of-session recap. Reducer-appended, persisted by the checkpointer. |

```python
# app/services/tutor_graph.py  (normative sketch)
from langgraph.graph import END, StateGraph
from app.schemas.tutor import TutorState

def build_tutor_graph(checkpointer):
    g = StateGraph(TutorState)
    g.add_node("understand", _node_understand)
    g.add_node("retrieve", _node_retrieve)
    g.add_node("respond", _node_respond)
    g.add_node("record", _node_record)
    g.set_entry_point("understand")
    g.add_conditional_edges("understand", _needs_grounding, {"yes": "retrieve", "no": "respond"})
    g.add_edge("retrieve", "respond")
    g.add_edge("respond", "record")
    g.add_edge("record", END)
    return g.compile(checkpointer=checkpointer)

def _needs_grounding(state: TutorState) -> str:
    return "yes" if state.get("needs_grounding") else "no"
```

### 2.1 The latency budget is the design constraint

Every node we add is round-trip latency before the learner hears anything. So:

- **`understand` is optional and cheap.** For plain conversational turns we skip the classifier
  entirely and let `respond` handle everything in one streamed call (the system prompt already
  tells it to correct + scaffold). `understand` only runs when the previous turn or a cheap
  regex/heuristic suggests a **grounded question** ("what does 〜 mean", "why is it は not が",
  "in my Bab 46…") — i.e. it is a fast gate, not a mandatory hop. Default: heuristic gate →
  `understand` runs ~1 in 5 turns.
- **`retrieve` is mostly pre-warmed.** Lesson vocab/grammar windows are fetched **once at session
  open** and cached in state (§3). Live retrieval only fires for an explicit reference the warm
  context can't answer.
- **`respond` streams.** First audio out is gated by *time-to-first-clause*, not full completion.

> Target felt latency end-of-speech → first tutor audio: **< ~900 ms** in `asia-southeast1`
> (STT final ~200–400 ms + first clause from Flash ~300–500 ms + TTS first chunk ~150 ms). Budget
> table in [`48`](48-realtime-tutor-websocket.md) §6.

---

## 3. State + the parallel tools

```python
# app/schemas/tutor.py  (normative)
import operator
from typing import Annotated, Literal, TypedDict

Level = Literal["beginner", "developing", "confident"]   # internal — NEVER an N-level in UI

class TurnMsg(TypedDict):
    turn_id: str
    role: Literal["learner", "tutor"]
    text: str                 # what was said (tutor = the spoken Japanese, scaffold stripped)
    romaji: str | None
    ts: str                   # ISO-8601

class Correction(TypedDict):
    original: str             # what the learner said
    fixed: str                # the natural Japanese
    note: str                 # one-line why, in ui_lang
    tag: str                  # grammar/vocab theme, feeds weak_points + end recap

class Scaffold(TypedDict):    # the "if you wanna say X, say Y" chip
    want: str                 # intent in ui_lang, e.g. "good morning"
    say_ja: str
    romaji: str

class TutorState(TypedDict, total=False):
    # --- session-constant (set once at open, see doc 48 §3) ---
    ui_lang: Literal["id", "en"]
    scenario_id: str | None                   # None / "free_talk" → open conversation (§5.1)
    lesson: int | None                        # materials are optional — grounding is a bonus
    level: Level                              # may drift mid-session (§4)
    placement: Placement                      # how level was cold-started (types in §4.1)
    live: LiveSignal                          # rolling capability signals (§4.1)
    level_pending: tuple[Level, int] | None   # (candidate band, consecutive turns) — hysteresis
    warm_vocab: list[str]                     # surfaces to prefer — heuristic at open, then LLM-curated (§3.1)
    warm_grammar: list[str]                   # grammar points to practice (LLM-curated, §3.1)
    warm_examples: list[str]                  # 1-3 example sentences to echo/adapt (LLM-curated, §3.1)
    weak_points: list[str]                    # recurring error themes from SRS/past sessions
    plan: list[str]                           # the director's micro-goals (§5; FREE_TALK_PLAN in free_talk)
    plan_idx: int

    # --- per turn (set by the service before .astream) ---
    pending_text: str                         # the committed learner utterance from STT
    history: list[TurnMsg]                    # last N turns fed as context (windowed)

    # --- produced by nodes ---
    intent: Literal["chitchat", "produce", "ask_grounded", "stuck", "meta"]
    needs_grounding: bool
    hints: list[str]                          # retrieved material snippets (context only)
    corrections: Annotated[list[Correction], operator.add]
    transcript: Annotated[list[TurnMsg], operator.add]   # persisted, checkpointer-appended
```

**Tools (`app/services/tutor_tools.py`)** — plain async functions, **invoked in parallel** from
`retrieve`, never as model-side tool-calls (a model tool-call round-trip is latency we refuse to
pay mid-turn):

| Tool | Source | Returns |
|------|--------|---------|
| `rag_materials(text, owner_id, lesson)` | `RagService` (doc 22) — filtered pgvector search + merge-back | 1–3 short grounded snippets (the learner's own pages) |
| `lookup_vocab(surfaces, ui_lang)` | `ContentRepo` | gloss + reading for words in play |
| `kanji_reading(chars)` | `kanji` table (doc 21) | on/kun + meaning for a kanji the learner stumbled on |
| `example_sentences(grammar_point, lesson)` | corpus section | 1–2 in-corpus examples |

```python
# app/services/tutor_graph.py
async def _node_retrieve(state: TutorState) -> dict:
    text, owner, lesson = state["pending_text"], state["_owner_id"], state.get("lesson")
    rag, vocab = await asyncio.gather(                      # parallel, bounded by a short timeout
        tools.rag_materials(text, owner_id=owner, lesson=lesson),
        tools.lookup_vocab(_surfaces(text), state["ui_lang"]),
    )
    return {"hints": _dedupe(rag + vocab)[:4]}              # context only — never quoted verbatim
```

> **Tenant isolation is non-negotiable** (ADR-009): every `rag_materials` call carries the
> `visibility/owner_id` filter through `VectorRepo` — enforced in the repo, not here. The tutor
> can only ever ground in the learner's own (or shared) materials.

Grounding is **soft**: hints bias word choice and let the tutor explain *from the learner's
book*, but the tutor is a conversation partner, not a cite-or-refuse Q&A bot (that was retired
F7). If nothing is retrieved, the tutor still answers naturally from its own competence and just
doesn't claim "your materials say…".

### 3.1 Personalized warm-up — don't reuse the same starter vocab every session

We have far more vocab/examples ingested (chapters 1-10) than any one session uses, so a fluent
learner shouldn't keep getting the same lesson-1-3 starter words. At open, **one cheap structured
LLM call** (`tutor_warmup.md` → `WarmupOut`, `services/tutor_warmup.build_warm_context`) curates
THIS session's material from a broad candidate pool of the learner's own vocab: ~10-15 fresh,
level-appropriate `target_vocab`, 1-3 `examples` to echo, 1-2 `grammar_focus` points, and a `theme`.
It's fed the learner's `weak_points` and **recent learner utterances** (from the last sessions'
transcripts) so it prefers words they haven't just used — the LLM judges "useful + fresh + speakable"
better than a heuristic could.

> **`warm_vocab` is a BACKGROUND palette, never a script.** `tutor_respond.md` is explicit that the
> real conversation always wins: the tutor uses a warm word only if it genuinely fits what the
> learner *actually said*, and must never drag in a place/person/thing they didn't bring up. (Early
> on this leaked: with 公園 in the palette the tutor asked "who are you going to the **park** with?"
> right after the learner said **supermarket** — and re-asked a question already answered. Fixed by
> demoting the palette and hard-requiring conversational consistency.) The curated `examples` are
> **not** injected into the per-turn reply prompt at all (they made the model parrot whole
> sentences) — they're kept for possible UI use; only `target_vocab`/`grammar_focus` seed the turn.

It runs **in the background on its own session** (`_personalize_warm_bg`, fire-and-forget via
`session_scope()`): the heuristic warm vocab (foundational lessons) carries the first turn(s), then
the service swaps in the curated `warm_*` (it owns that state) so later turns pick it up — **no added
latency to the greeting**, and never sharing the live conversation's session. Best-effort: any
failure (thin corpus, LLM hiccup) silently keeps the heuristic vocab. Metered as `tutor_warmup`.

---

## 4. Capability detection & adaptation — meet the learner where they are

The single most important reliability property for a non-Japanese learner is that the tutor
**talks at a level they can actually follow** — and keeps doing so as the conversation drifts.
Three findings from the prior art (§10) anchor the design:

- **Comprehensible input + i+1** (Krashen): pitch just above current ability — too hard and the
  learner shuts down; too easy and nothing sticks.
- **Scaffolding in the ZPD** (Vygotsky): input alone is insufficient — the `scaffold` chip is the
  assist that lets the learner produce what they couldn't unaided.
- **Low affective filter** (translanguaging research): anxiety blocks acquisition, and **strategic
  use of the learner's own language (EN/ID) lowers it** for beginners and prevents breakdowns when
  a word is missing. Bilingual glue is therefore a *feature*, dialed down as the learner grows —
  not a failure of immersion.

### 4.1 Resolving `level` — cold start, then every turn

`level` is a 3-band internal estimate: resolved at open from the **profile** (stable), then
**re-estimated each turn** from **live signals** (volatile), with **hysteresis** so it never flaps
mid-conversation.

```python
# app/schemas/tutor.py
class LiveSignal(TypedDict, total=False):
    turns: int          # learner turns so far this session
    ja_ratio: float     # share of the learner's words that were Japanese (vs EN/ID)
    error_rate: float   # corrections / learner turns (rolling)
    mean_len: float     # mean learner utterance length (chars) — fluency proxy
    stall_rate: float   # share of turns needing a scaffold / long hesitation

class Placement(TypedDict, total=False):
    self_report: Level | None   # optional onboarding self-select ("new / some / comfortable")
    source: Literal["profile", "self_report", "conversational", "default"]
```

```python
# app/services/tutor_service.py
def resolve_level(profile, live: LiveSignal, placement: Placement) -> Level:
    # 1) cold start — a brand-new user has no kanji / lesson history
    if profile.is_new:                       # no XP, no kanji known, no lessons done
        base = placement.get("self_report") or "beginner"   # kind default, never overwhelming
    else:
        base = ("beginner"   if profile.kanji_known < 60  else
                "developing" if profile.kanji_known < 250 else "confident")
    # 2) live adaptation — only once there's enough evidence (no first-turn whiplash)
    if live.get("turns", 0) >= 3:
        if live["ja_ratio"] > 0.7 and live["error_rate"] < 0.2 and live["mean_len"] > 12:
            base = _up(base)                 # outperforming the profile → stretch them
        if (live["ja_ratio"] < 0.2 or live["stall_rate"] > 0.5):
            base = _down(base)               # struggling → ease down, raise scaffolding
    return base
```

> **Hysteresis, not flapping.** A new band must hold for **two consecutive turns**
> (`level_pending` in state) before it takes effect; one great or one rough turn never yanks the
> register. `record` commits the change so it persists across resume.

**Cold start without a quiz.** New users are placed kindly at `beginner` (or their optional
onboarding self-report — FE [`35`](../../frontend/docs/35-feature-ai-tutor-realtime.md) §3). There is
no test screen.

> **As-built gentle policy (overrides the pure function above).** `resolve_level`'s
> `kanji_known`-derived base and its `_up()` branch are the original design, but **reading kanji ≠
> speaking** and testing showed auto-promotion felt too hard. So `TutorService` (a) **opens every
> session at `self_report or "beginner"`** (never the profile/kanji-derived band), and (b) in
> `_apply_capability` **clamps the committed level so inference NEVER ramps UP** — it only ever
> *eases down* on struggle (a calming "slower" cue). A higher band opens **only** from an explicit
> self-report at the entry sheet (and is still N4-capped). Net: a session stays at its opening level
> or gets gentler — it never gets harder on its own.

### 4.2 What the level drives (all in the prompt, §5 — agent code stays the same)

| Level | Tutor register | Scaffold density | Speed / length | Correction style | L1 (EN/ID) glue |
|-------|----------------|------------------|----------------|------------------|-----------------|
| **beginner** | slow, simple Japanese | high — offer the phrase first ("you can say 〜") | short turns, romaji on, 1 idea | gentle recast, no jargon | liberal — lower anxiety |
| **developing** | mostly Japanese | medium — offer on a stall | normal pace, occasional romaji | recast + brief metalinguistic note | only on new words |
| **confident** | natural, casual where it fits | low — only when asked | longer, fuller turns | nuanced, contrastive | rare |

The product owner's example — *"if you wanna say Good Morning you can say おはよう (ohayō)"* — is a
beginner **`scaffold`** chip (§6): rendered distinctly by the FE, **never read aloud**.

### 4.3 Anti-drift — keep the level from sliding back over a long chat

Research on **CEFR alignment drift** (§10) shows an LLM told to "speak like a beginner" reverts to
its default complexity within ~9 turns. We counter it three ways — none relying on the system
prompt alone:

1. **Re-inject *concrete* constraints every turn**, not the adjective "beginner".
   `tutor_respond.md` receives explicit ceilings recomputed from `level` each turn — e.g. *max ~12
   Japanese chars/sentence, 〜です/〜ます + the lesson's grammar only, kanji limited to `warm_vocab`,
   romaji on*. Concrete > adjectival.
2. **Windowed history** (`history[-_CONTEXT_TURNS:]`) so the model isn't anchored to its own
   earlier (already-drifted) output across the whole session.
3. **Cheap complexity guard.** A heuristic on the spoken text (mean sentence length,
   out-of-`warm_vocab` kanji ratio) — or a `_side_channel` flag — detects when a reply ran harder
   than the level allows; the flag nudges `stall_rate` and the next turn's prompt ("you went too
   fast — simplify"). This is the deployable version of the paper's "select outputs meeting the
   difficulty threshold" without training a classifier.

> **No JLPT in any of this surfaces to the user.** `level` and the internal `jlpt` grounding field
> are metadata only; the learner never sees "N4/beginner" — copy stays the friendly "Japanese
> companion" voice (root `CLAUDE.md` §positioning). The FE may hint *"the tutor's matching your
> pace"* but never a band name.

---

## 5. The director — guiding step by step, no UI

A tutor that just free-associates isn't *teaching*. The **director** is a tiny plan of
conversational micro-goals held in `state["plan"]`, seeded from the scenario + lesson + level,
and advanced as the learner clears each one. It is **not** a UI flow — there are no screens,
buttons, or steps the learner sees. It is pacing the agent applies through what it says next.

```python
# seeded at session open (app/services/tutor_service.py)
PLANS = {
  "jibun_shoukai": ["greet + name", "where you're from", "your work or study",
                    "a hobby", "wrap up politely"],
  "combini":       ["greet the clerk", "ask where an item is", "ask the price",
                    "pay + bag question", "thanks + leave"],
  "lesson_review": [],   # generated from warm_grammar: one micro-goal per target grammar point
}
```

Rules the prompt enforces (§5 prompt):

- **Steer, don't railroad.** Nudge toward `plan[plan_idx]`; if the learner takes the chat
  somewhere useful, follow — then ease back.
- **Advance on success.** When the learner produces the current micro-goal acceptably, `record`
  bumps `plan_idx` and the next turn opens the next goal ("いいね！じゃあ、お仕事は？").
- **Back off on struggle.** Two failed attempts at a goal → drop difficulty (recast, give the
  scaffold, slow down) before moving on; never pile on.
- **Reply, never prompt.** The tutor **only ever responds to something the learner said** — it does
  not fire an unprompted turn at a quiet learner (the old autonomous "silence nudge" was removed
  after testing: it felt like the app talking to itself). A learner who's stuck taps the **Hint**
  control, which makes the *next* learner-initiated turn a short encouragement + one easy phrase to
  try ("you can say 『わたしは … です』"). Quiet just waits — bounded by the 3-min countdown (doc 48 §5.2).
- **Finite + graceful.** When `plan_idx` runs past the end, the tutor free-converses around the
  scenario until quota, the countdown, or the learner ends — then the session recap (doc 48 §8)
  evaluates the session: wins, what to work on, the top corrections, and one takeaway tip.

`record` owns plan advancement so it is **persisted** (resume picks up mid-plan):

```python
def _node_record(state: TutorState) -> dict:
    turn = _tutor_turn_msg(state)                  # the spoken line (scaffold stripped)
    adv = 1 if state.get("_goal_met") else 0
    return {"transcript": [state["_learner_msg"], turn],
            "corrections": state.get("_new_corrections", []),
            "plan_idx": state["plan_idx"] + adv}
```

### 5.1 Modes — scenario, lesson-review, or free talk (materials are optional)

The tutor does **not** require a chapter, lesson, or material to run — grounding is a bonus, not a
precondition (§3). Three entry modes seed the director differently; **capability adaptation (§4) is
identical in all three**:

| Mode | `scenario_id` | `lesson` | Director `plan` | Grounding |
|------|---------------|----------|-----------------|-----------|
| **scenario** | a roleplay key (`combini`, `jibun_shoukai`, …) | optional | the scenario's micro-goals | warm vocab if a lesson is attached |
| **lesson_review** | `"lesson_review"` | a chapter the learner picked | one micro-goal per `warm_grammar` point | that lesson's vocab/grammar windows |
| **free_talk** | `null` / `"free_talk"` | `null` | **`FREE_TALK_PLAN`** (getting-to-know-you ladder) | live RAG only if the learner references their own materials |

In `free_talk` the director still has somewhere to go: a gentle **getting-to-know-you ladder**
(`FREE_TALK_PLAN` — where they're from → work/study → a hobby → a food/place → how their day is) so
the tutor always has a next topic and **never dead-ends**. (Before this, `free_talk` had an empty
plan and `_goal()` was `None`, so after the opener the model produced a flat "はじめまして…" with no
follow-up and the learner was stranded — there is no auto-nudge to rescue them, §5.1.) The plan is a
*suggestion*: if the learner takes the chat somewhere nice, the tutor follows; `tutor_respond.md`
also hard-requires every turn to end with a question or a clear invitation to speak. `scenario_id` is **optional end-to-end** (state, contract, the `start` frame —
doc 48 §9); a missing scenario means free talk, **never an error**.

---

## 6. The `respond` node — streaming text into chunked speech

This is where latency is won or lost. The reply is generated **streaming**, split into clauses at
Japanese/Latin sentence boundaries, and each clause is pushed to the pipeline the instant it is
complete so TTS can start speaking it. We use LangGraph's **custom stream writer** so the WS
service consumes clause chunks as they emerge, not after the whole turn.

```python
# app/services/tutor_graph.py
from langgraph.config import get_stream_writer
from app.providers.llm import LLMProvider, usage_from_raw
from app.prompts import render, version

_BOUNDARY = "。！？!?…\n"          # clause flush points (＋ 、 after a min length)

async def _node_respond(state: TutorState) -> dict:
    writer = get_stream_writer()                     # streams {kind, ...} chunks to the service
    prompt = render(
        "tutor_respond",
        ui_lang=state["ui_lang"], level=state["level"], scenario=state["scenario_id"],
        goal=_current_goal(state), warm_vocab=", ".join(state["warm_vocab"][:40]),
        warm_grammar=", ".join(state["warm_grammar"]), weak=", ".join(state["weak_points"]),
        hints="\n".join(state.get("hints", [])),
        history=_as_dialogue(state["history"][-_CONTEXT_TURNS:]),
        learner=state["pending_text"],
    )
    model = LLMProvider.chat(temperature=0.6, streaming=True)
    buf, spoken = "", []
    async for chunk in model.astream(prompt):        # token deltas
        buf += chunk.content
        while (cut := _clause_cut(buf, _BOUNDARY)) is not None:
            clause, buf = buf[:cut], buf[cut:]
            writer({"kind": "clause", "text": clause})   # → caption + TTS immediately
            spoken.append(clause)
    if buf.strip():
        writer({"kind": "clause", "text": buf}); spoken.append(buf)
    side = await _side_channel(state, "".join(spoken))   # see below
    writer({"kind": "side", **side})
    return {"_tutor_text": "".join(spoken), "_new_corrections": side["corrections"],
            "_goal_met": side["goal_met"]}
```

**The spoken line is natural teacher speech** (revised 2026-06-15). The tutor *does* say its
advice aloud — when the learner reaches for a word in their own language or stalls, the spoken
reply itself offers the Japanese ("good evening は『こんばんは』ですよ") and invites them to try, and a
mistake is fixed by simply recasting it correctly. What it never does is read out machine labels
("CORRECTION:") or a romaji gloss. Alongside the speech, a tiny **structured side-channel** runs
right after the stream — one cheap structured call — that yields the same advice as tappable chips
the FE renders (a visual echo of what was said), plus the tagged corrections that feed the recap:

```python
# app/schemas/tutor.py
class TutorSide(TypedDict):
    corrections: list[Correction]     # gentle recasts of the learner's last utterance
    scaffold: Scaffold | None         # the "if you wanna say X → say Y" chip
    new_vocab: list[str]              # surfaces worth a glance
    goal_met: bool                    # did the learner clear the current micro-goal
```

Cost/latency notes:

- **`tutor_respond` runs on Flash** (`LLMProvider.chat`), temp ~0.6 for natural speech. The deep
  contrastive grammar **aside** (rare, learner explicitly asks "explain why") may `escalate` to
  Pro — but it runs **off the hot path** as a follow-up the FE requests, never blocking the next
  conversational turn.
- The **side-channel** is small and can lag the audio by a beat — chips appear just after the
  tutor starts speaking, which is fine. It also returns `reply_romaji` + `reply_en` (comprehension
  helpers shown under the bubble) — doc 48 §9.
- **TTS pronunciation:** the spoken text is passed through `japanese.to_spoken` first so a topic
  particle reads correctly (おなまえ**は** → "onamae **wa**", not "ha"); the caption keeps proper は.
- Token usage is read via `usage_from_raw` and metered as operation `tutor_turn`
  (doc 48 §7, doc 12 §5).

> Streaming consumption on the service side (`graph.astream(..., stream_mode=["custom","values"])`)
> and the clause → TTS hand-off are specified in [`48`](48-realtime-tutor-websocket.md) §4–6.

---

## 7. Interruptibility at the agent layer

Barge-in is orchestrated by the WS service (doc 48 §5), but the agent must cooperate so its
**memory matches what the learner actually heard**:

- The `respond` stream runs as a **cancelable task**. On barge-in the service cancels it; the node
  catches `CancelledError`, and `record` writes only the clauses that were **actually emitted to
  TTS** (the service reports the truncation point) as the tutor turn — not the full intended
  reply. Otherwise the tutor would "remember" saying things the learner cut off.
- The interrupting learner utterance becomes the next `pending_text`; the graph re-enters at
  `understand`/`respond` immediately.
- The director does **not** advance `plan_idx` on an interrupted turn.

```python
# truncation contract: the service passes how far TTS actually got
def _node_record(state):
    spoken = state.get("_spoken_through") or state.get("_tutor_text")   # truncated on barge-in
    ...
```

---

## 8. Prompts (versioned, `app/prompts/*.md`)

All prompts load via `app.prompts.render(name, **kw)` and are content-hashed by `version(name)`
for tracing (ADR-015; no hardcoded prompts). New files for the tutor:

| File | Used by | Contract (summary) |
|------|---------|--------------------|
| `tutor_respond.md` | `respond` | Speak short, natural Japanese obeying the **concrete `{constraints}`** for `{level}` (sentence-length / grammar / kanji ceilings, romaji policy — §4.3, the anti-drift lever); pursue `{goal}`; treat `{warm_vocab}`/`{warm_grammar}` as a **background palette only — the real conversation always wins, never force a word the learner didn't bring up**; gently recast errors; never read corrections aloud; honor `{hints}`; **never name a JLPT level.** Hard rules: **respond to what they ACTUALLY said** (right place/topic/answer) and **never re-ask something already answered**. Three response modes: **A** (Japanese answer → EXACTLY ONE of: **fix-then-retry** if there's a clear mistake [natural version + short `{ui_lang}` note + "try saying it!" — and **no** new question, so the learner isn't torn between retrying and answering], OR react + ask one tiny question if it was fine — never both in a turn), **B** (mostly `{ui_lang}` / "how do you say X" → **always teach the phrase they wanted**, explaining **in `{ui_lang}`** — English for `en`, Indonesian for `id` — NOT in Japanese (`「…」と言います` is wrong; a beginner can't follow a Japanese explanation)), **C** (mis-heard / garbled / contradicts a known fact like the name → **clarify** "did you mean…?", keep prior facts). The reliable correction surface is the side-channel chip (`tutor_side.md`, in `{ui_lang}`); the *spoken* mode-A recast is best-effort since `respond` streams before the side-channel runs. `{help_hint}` is a **deterministic** mode-B/C trigger the graph injects when the turn's `ja_ratio < _HELP_JA_RATIO`. |
| `tutor_side.md` | `_side_channel` | From the learner utterance + tutor reply, emit `TutorSide` JSON: 0–2 `corrections` (original/fixed/note in `{ui_lang}`/tag), at most one `scaffold` (`want`→`say_ja`+romaji), `new_vocab`, `goal_met`, `too_hard`, and the comprehension helpers — server-authored `reply_romaji`/`reply_en` (for the tutor line, reliable across kanji) + `learner_romaji`/`learner_en` (backfills the learner bubble via `learner_meta`). |
| `tutor_understand.md` | `understand` | Classify `intent`, set `needs_grounding`, extract surfaces; one small JSON. (Skipped on the chit-chat fast path, §2.1.) |
| `tutor_warmup.md` | `build_warm_context` (open, bg) | **The personalization skill (§3.1).** From a candidate pool of the learner's own corpus vocab + their `weak_points` + recent utterances, emit `WarmupOut` JSON: `target_vocab` (10-15 fresh, level-appropriate surfaces), `examples` (1-3 short sentences), `grammar_focus` (1-2 points), `theme`. Curates a varied, speakable slice so a fluent learner isn't stuck on starter vocab. |
| `tutor_recap.md` | `_send_recap` | **The evaluation skill.** From the whole session (transcript + tagged corrections + cleared goals), emit `RecapOut` JSON: `wins` (2–4 concrete positives), `improve` (what to work on, grounded in the recurring correction themes), `tip` (one focused phrase/pattern to try next time). All `{ui_lang}`, encouraging, never a grade. Themes here become the next session's `weak_points` (§3, doc 48 §8). |

`tutor_respond.md` is the **only** place the bilingual-scaffold personality lives — keep it tuned
there, not in code. It explicitly carries the product owner's framing: *push Japanese; when the
learner gropes for a word or code-switches into EN/ID, hand them the Japanese they wanted
("you can say 〜") rather than switching the lesson into English.*

---

## 9. Reuse + boundaries

| Reuses | From |
|--------|------|
| `LLMProvider.chat(streaming=True)` / `.structured(...)`, `usage_from_raw` | `app/providers/llm.py` (doc 23, 25) |
| `RagService` filtered retrieval + merge-back | doc 22 |
| LangGraph checkpointer (`AsyncPostgresSaver` + MemorySaver fallback) | `app/db/checkpointer.py` (doc 34) |
| Lesson vocab/grammar windows, `weak_points` | `ContentRepo`, SRS repos + prior-session recap (§3, doc 48 §8) |
| Quota metering (`tutor_turn` tokens; audio in doc 48) | doc 12 §5 |

Does **not**: hold audio, expose any provider key (ADR-004), call Gemini REST by hand (ADR-015),
mint SRS cards (retired F2), or surface a JLPT level.

---

## 10. Prior art & design principles (June 2026 research)

The design above is deliberately aligned with how the strongest conversational tutors behave and
with L2-acquisition research, so the tutor feels **smooth and reliable for a non-Japanese learner**.
What we took from each:

| Source / finding | What we adopted |
|------------------|-----------------|
| **Duolingo "Video Call" (Lily)** — adapts to level, **remembers past calls**, a consistent witty persona keeps it engaging; post-call transcript of wins + fixes | Cross-session memory via the `weak_points` seed (§3) + the recap (doc 48 §8); one warm persona lives in `tutor_respond.md`; the recap *is* the "what you did well / could improve" |
| **Speak / Langua** — correct *in context*, **don't stop the learner every sentence**; turn mistakes into targeted practice | Corrections ride the side-channel (§6), 0–2/turn, never breaking the spoken flow; tagged corrections feed `weak_points` for the next session |
| **Beginners → structured path; intermediate → open conversation** | Mode table (§5.1): scenarios / lesson-review for `beginner`, leaner structure or free talk for `confident` |
| **Recast (implicit) vs metalinguistic (explicit) corrective feedback** — recast is smooth, metalinguistic *generalizes* better to new cases | Hybrid: a gentle spoken recast **plus** a one-line metalinguistic `note` chip — smoothness *and* retention |
| **Comprehensible input (i+1) + ZPD scaffolding** | Concrete level ceilings (§4.3) hold input at i+1; the `scaffold` chip is the ZPD assist |
| **Affective filter + translanguaging** — anxiety blocks input; strategic L1 helps anxious beginners | Liberal EN/ID glue at `beginner`, faded by level (§4.2); corrections never use "wrong"/red (FE) |
| **CEFR alignment drift** — a prompted level decays toward the model's default over a long chat | Per-turn *concrete* constraints + windowed history + a complexity guard (§4.3), not prompt-only |
| **Semantic / hybrid turn-taking** beats silence-only VAD for hesitant speakers | Level-adaptive endpointing + "still thinking" handling (doc 48 §5.1) |

> **References:** Duolingo blog — *Video Call / Lily*; product comparisons (Langua, Speak,
> TalkPal); Rod Ellis et al. on implicit vs explicit corrective feedback; Krashen (input +
> affective filter) and Vygotsky (ZPD); *Alignment Drift in CEFR-prompted LLMs for Interactive
> Spanish Tutoring* (arXiv 2505.08351); LiveKit & ElevenLabs on turn detection and barge-in. URLs
> in [`48`](48-realtime-tutor-websocket.md) §12.

---

## 11. Acceptance criteria (trace F1 stories 1-1..1-4)

| AC | Test |
|----|------|
| Plain conversational turn skips `understand` + `retrieve` (fast path) | `test_tutor_fastpath_no_tools` |
| Grounded ask fires parallel tools with owner_id filter | `test_tutor_retrieve_parallel_tenant_filter` |
| Reply streams clause-by-clause (first clause before completion) | `test_tutor_respond_streams_clauses` |
| Side-channel yields scaffold + corrections, not spoken | `test_tutor_side_channel_shape` |
| Director advances on success, eases on struggle, persists `plan_idx` | `test_tutor_director_plan` |
| Cold start places a new user (self-report/default); first turns stretch up | `test_tutor_cold_start_placement` |
| Level change needs 2 consecutive turns of evidence (hysteresis, no flap) | `test_tutor_level_hysteresis` |
| Level shifts down when learner struggles, up when outperforming | `test_tutor_level_adapts` |
| Per-turn concrete level constraints re-injected (anti-drift) | `test_tutor_level_constraints_per_turn` |
| Free talk (no scenario/lesson) runs with the getting-to-know-you ladder, keeps asking | `test_e2e_free_talk_greets_converses_and_recaps`, `test_free_talk_multiturn_keeps_conversation_going` |
| Barge-in truncates tutor memory to spoken clauses | `test_tutor_record_truncates_on_interrupt` |
| No JLPT/level string in any tutor output | `test_tutor_no_jlpt_leak` (eval) |

---

> Realtime audio plumbing + WS protocol + barge-in: [`48-realtime-tutor-websocket.md`](48-realtime-tutor-websocket.md).
> Contract: [`10-api-contract.md`](10-api-contract.md) §6.7. FE:
> [`../../frontend/docs/35-feature-ai-tutor-realtime.md`](../../frontend/docs/35-feature-ai-tutor-realtime.md).
> Superseded engine (history): `16-voice-websocket-speaking.md` (removed).

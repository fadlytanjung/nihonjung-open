"""LangGraph multi-agent generation (doc 39 §2/§4).

Orchestrator: `prepare_author` → `author` → `prepare_explain` → `explain` → END.
Author gets material + compact vocab CSV. Explain gets compact exercise CSV + filtered vocab only
(no material replay — saves ~15k input tokens).
"""
from __future__ import annotations

from typing import TypedDict

from langgraph.graph import END, StateGraph

from app.prompts import render, version
from app.providers.llm import LLMProvider, usage_from_raw
from app.schemas.exercise import (
    GeneratedChapterAuthor,
    GeneratedExercise,
    GeneratedExerciseAuthor,
    chapter_explain_schema,
)
from app.schemas.generation import GenerateParams
from app.services.generation_context import (
    format_exercises_csv,
    format_vocab_csv,
    load_vocab_pool,
    pack_from_state,
    pack_to_state,
    vocab_pack_for_author,
    vocab_pack_for_explain,
)

AUTHOR_PROMPT = "exercise_author"
EXPLAIN_PROMPT = "exercise_explain"

# Author still needs full chapter markdown; explain step omits it.
_AUTHOR_MATERIAL_CAP = 20_000


class GenState(TypedDict, total=False):
    material: str
    vocab_pool: dict[str, list[dict[str, str | None]]]
    params: GenerateParams
    author_prompt: str
    explain_prompt: str
    draft: list[GeneratedExerciseAuthor]
    items: list[GeneratedExercise]
    usage: tuple[int, int]


def _langs(params: GenerateParams) -> list[str]:
    return params.langs or ["id", "en"]


def _budget(params: GenerateParams) -> str:
    return ", ".join(f"{k}:{v}" for k, v in params.counts_by_type.items()) or "a balanced set"


def _prepare_author(state: GenState) -> GenState:
    p = state["params"]
    pack = vocab_pack_for_author(pack_from_state(state.get("vocab_pool")))
    prompt = render(
        AUTHOR_PROMPT,
        level=p.level,
        langs="+".join(_langs(p)),
        budget=_budget(p),
        material=(state["material"] or "")[:_AUTHOR_MATERIAL_CAP],
        vocab_csv=format_vocab_csv(pack),
    )
    return {**state, "author_prompt": prompt}


async def _author(state: GenState) -> GenState:
    model = LLMProvider.structured(GeneratedChapterAuthor, include_raw=True)
    result = await model.ainvoke(state["author_prompt"])
    parsed = result.get("parsed") if isinstance(result, dict) else result
    draft = list(parsed.exercises) if parsed else []
    in_u, out_u = usage_from_raw(result.get("raw")) if isinstance(result, dict) else (0, 0)
    prev = state.get("usage", (0, 0))
    return {**state, "draft": draft, "usage": (prev[0] + in_u, prev[1] + out_u)}


def _prepare_explain(state: GenState) -> GenState:
    p = state["params"]
    draft = state.get("draft") or []
    pool = pack_from_state(state.get("vocab_pool"))
    relevant = vocab_pack_for_explain(pool, draft)
    prompt = render(
        EXPLAIN_PROMPT,
        level=p.level,
        langs="+".join(_langs(p)),
        exercises_csv=format_exercises_csv(draft),
        vocab_csv=format_vocab_csv(relevant),
    )
    return {**state, "explain_prompt": prompt}


async def _explain(state: GenState) -> GenState:
    draft = state.get("draft") or []
    if not draft:
        return {**state, "items": []}

    # EN required in the schema when it's a served language → the model can't silently skip it
    # (an optional explanation_en made the validator drop every item on bilingual runs).
    schema = chapter_explain_schema("en" in _langs(state["params"]))
    model = LLMProvider.structured(schema, include_raw=True)
    result = await model.ainvoke(state["explain_prompt"])
    parsed = result.get("parsed") if isinstance(result, dict) else result
    patches = {p.index: p for p in (parsed.exercises if parsed else [])}
    in_u, out_u = usage_from_raw(result.get("raw")) if isinstance(result, dict) else (0, 0)
    prev = state.get("usage", (0, 0))
    usage = (prev[0] + in_u, prev[1] + out_u)

    items: list[GeneratedExercise] = []
    for i, raw in enumerate(draft):
        patch = patches.get(i)
        content = dict(raw.content or {})
        if patch and patch.explain_meta:
            content["explain_meta"] = patch.explain_meta.model_dump()
        items.append(GeneratedExercise(
            type=raw.type,
            skill=raw.skill,
            difficulty=raw.difficulty,
            content=content,
            grading=raw.grading,
            explanation_id=patch.explanation_id if patch else None,
            explanation_en=patch.explanation_en if patch else None,
            explanation_romaji=patch.explanation_romaji if patch else None,
            evidence_chunk_ids=raw.evidence_chunk_ids,
        ))
    return {**state, "items": items, "usage": usage}


def build_generation_graph():
    g = StateGraph(GenState)
    g.add_node("prepare_author", _prepare_author)
    g.add_node("author", _author)
    g.add_node("prepare_explain", _prepare_explain)
    g.add_node("explain", _explain)
    g.set_entry_point("prepare_author")
    g.add_edge("prepare_author", "author")
    g.add_edge("author", "prepare_explain")
    g.add_edge("prepare_explain", "explain")
    g.add_edge("explain", END)
    return g.compile()


_GRAPH = None


def _graph():
    global _GRAPH
    if _GRAPH is None:
        _GRAPH = build_generation_graph()
    return _GRAPH


async def run_generation(
    material: str,
    params: GenerateParams,
    *,
    chapter_no: int | None = None,
) -> tuple[list[GeneratedExercise], tuple[int, int]]:
    pool = await load_vocab_pool(chapter_no)
    final = await _graph().ainvoke({
        "material": material,
        "params": params,
        "vocab_pool": pack_to_state(pool),
    })
    return final.get("items", []), final.get("usage", (0, 0))


def prompt_version() -> str:
    return f"{version(AUTHOR_PROMPT)}+{version(EXPLAIN_PROMPT)}"


async def build_vocab_context(chapter_no: int | None) -> str:
    """Backward-compatible helper — compact CSV for callers/tests."""
    pool = vocab_pack_for_author(await load_vocab_pool(chapter_no))
    return format_vocab_csv(pool)

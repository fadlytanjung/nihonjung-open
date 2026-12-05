"""Kanji study + LLM explain (doc 31, spec 001) — LangGraph over LLMProvider.structured.

The division of labour is the point of this module: the **model writes words**
(`KanjiExplainDraft`), **code owns facts** (readings, the 訓/音 hint, the text to speak, strokes)
and **code decides whether the words may be shown** (`kanji_explain_rules.check_draft`). A lesson
that fails the checks gets one corrective retry; one that fails twice is an honest 503 and is
never cached.
"""
from __future__ import annotations

import json
import logging
import uuid
from typing import TypedDict

from langgraph.graph import END, StateGraph

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.models import Kanji
from app.prompts import render
from app.providers.llm import LLMProvider, is_rate_limited, usage_from_raw
from app.repositories.content_repo import ContentRepo
from app.repositories.llm_cache_repo import LlmCacheRepo
from app.schemas.kanji import (
    PROMPT_VERSION,
    KanjiExplainDraft,
    KanjiExplainOut,
    KanjiStudyOut,
    VocabStudyRow,
)
from app.services import kanji_explain_rules as rules
from app.services.quota_service import QuotaService

log = logging.getLogger(__name__)

# Sentinel "owner" of shared (cross-user) cache rows: the explain payload is user-independent, so it
# lives under one fixed id keyed by (char, ui_lang) rather than per user. The llm_cache table has no
# FK on user_id, so a nil UUID is a safe, self-documenting "not a real user" marker.
SHARED_EXPLAIN_UID = uuid.UUID("00000000-0000-0000-0000-000000000000")

MAX_ATTEMPTS = 2  # the first draft + one corrective retry
_LANG_NAME = {"id": "Indonesian", "en": "English"}
_HEADLINE_EXAMPLE = {"id": "✋ Tangan", "en": "✋ Hand"}
_BUSY = "The AI is busy right now — please try again in a moment."


class ExplainState(TypedDict, total=False):
    char: str
    ui_lang: str
    user_id: uuid.UUID
    kanji_row: dict
    vocab: list
    rag_excerpt: str
    draft: KanjiExplainDraft | None
    problems: list[str]
    attempts: int
    usage: tuple[int, int]  # (input_tokens, output_tokens), summed over attempts


def _primary_reading(kanji: Kanji) -> str | None:
    for lst in (list(kanji.kun_yomi or []), list(kanji.on_yomi or [])):
        if lst and (r := (lst[0] or "").strip()):
            return r
    return None


def _section_label(lesson: int | None) -> str | None:
    if lesson is None:
        return None
    return f"Lesson {lesson}"


def _vocab_rows(vocab_list) -> list[VocabStudyRow]:
    rows: list[VocabStudyRow] = []
    for v in vocab_list:
        rows.append(
            VocabStudyRow(
                surface=v.surface,
                reading=v.reading,
                furigana=v.reading,
                gloss_id=v.gloss_id,
                gloss_en=v.gloss_en,
                lesson=v.lesson,
                section_label=_section_label(v.lesson),
                locked=False,
                from_library=True,
            )
        )
    return rows


def _correction(problems: list[str]) -> str:
    if not problems:
        return ""
    listed = "\n".join(f"- {p}" for p in problems)
    return (
        "\n## Your previous lesson was rejected\n"
        f"Write the whole lesson again and fix every problem:\n{listed}\n"
    )


class KanjiExplainService:
    def __init__(
        self,
        content: ContentRepo,
        quota: QuotaService,
        cache: LlmCacheRepo,
        settings: Settings | None = None,
    ):
        self.content = content
        self.quota = quota
        self.cache = cache
        self.settings = settings or get_settings()
        self._graph = self._build_graph()

    def _build_graph(self):
        g = StateGraph(ExplainState)
        g.add_node("load_context", self._node_load_context)
        g.add_node("generate", self._node_generate)
        g.set_entry_point("load_context")
        g.add_edge("load_context", "generate")
        g.add_conditional_edges(
            "generate",
            lambda s: "retry" if s.get("problems") and s.get("attempts", 0) < MAX_ATTEMPTS else "done",
            {"retry": "generate", "done": END},
        )
        return g.compile()

    async def _node_load_context(self, state: ExplainState) -> ExplainState:
        char = state["char"]
        kanji = await self.content.get_kanji(char)
        if kanji is None:
            raise AppError("not_found", 404, "Kanji not found")
        vocab = await self.content.vocab_for_kanji(char, limit=8)
        return {
            **state,
            "kanji_row": {
                "char": kanji.char,
                "on_yomi": list(kanji.on_yomi or []),
                "kun_yomi": list(kanji.kun_yomi or []),
                "meaning_id": kanji.meaning_id,
                "meaning_en": kanji.meaning_en,
                "mnemonic": kanji.mnemonic,
                "strokes": kanji.strokes,
            },
            "vocab": list(vocab),
            "rag_excerpt": "",
        }

    def _prompt(self, state: ExplainState) -> str:
        k = state["kanji_row"]
        ui_lang = state["ui_lang"]
        first, second = ("meaning_id", "meaning_en") if ui_lang == "id" else ("meaning_en", "meaning_id")
        return render(
            "kanji_explain",
            char=k["char"],
            on_yomi=", ".join(rules.clean_reading(r) for r in k["on_yomi"]) or "none",
            kun_yomi=", ".join(rules.clean_reading(r) for r in k["kun_yomi"]) or "none",
            meaning=k.get(first) or k.get(second) or "unknown",
            mnemonic_source=k.get("mnemonic") or "none",
            compounds_json=json.dumps(
                rules.compounds_for_prompt(state["vocab"], ui_lang), ensure_ascii=False
            ),
            rag_excerpt=state.get("rag_excerpt") or "none",
            ui_lang=ui_lang,
            ui_lang_name=_LANG_NAME[ui_lang],
            headline_example=_HEADLINE_EXAMPLE[ui_lang],
            correction=_correction(state.get("problems") or []),
        )

    async def _node_generate(self, state: ExplainState) -> ExplainState:
        """One model attempt, then the code-side repair + check. `problems` drives the retry edge."""
        k = state["kanji_row"]
        prompt = self._prompt(state)
        model = LLMProvider.structured(KanjiExplainDraft, include_raw=True)
        result = await model.ainvoke(prompt)
        in_tok, out_tok = usage_from_raw(result.get("raw"))
        if in_tok == 0 and out_tok == 0:  # provider omitted usage → conservative estimate
            in_tok, out_tok = max(1, len(prompt) // 4), 400
        prev_in, prev_out = state.get("usage", (0, 0))

        draft = result.get("parsed")
        checks = {"char": k["char"], "ui_lang": state["ui_lang"], "vocab": state["vocab"]}
        if draft is not None:
            draft = rules.repair_draft(draft, **checks)
        problems = rules.check_draft(draft, **checks)
        attempts = state.get("attempts", 0) + 1
        if problems:
            log.warning("kanji explain %s/%s attempt %d rejected: %s",
                        k["char"], state["ui_lang"], attempts, "; ".join(problems))
        return {
            **state,
            "draft": draft,
            "problems": problems,
            "attempts": attempts,
            "usage": (prev_in + in_tok, prev_out + out_tok),
        }

    @staticmethod
    def _assemble(draft: KanjiExplainDraft, k: dict, *, has_vocab: bool) -> KanjiExplainOut:
        """Model words + code facts → the API DTO. Readings and strokes are the kanji row's."""
        return KanjiExplainOut(
            char=k["char"],
            reading_hint=rules.reading_hint(k["on_yomi"], k["kun_yomi"]),
            speak_text=rules.speak_text(k["on_yomi"], k["kun_yomi"]),
            headline=draft.headline.strip(),
            meaning_summary=draft.meaning_summary.strip(),
            mnemonic=draft.mnemonic.strip(),
            reading_guide=draft.reading_guide.strip(),
            usage_notes=(draft.usage_notes or "").strip() or None,
            strokes=k.get("strokes"),
            sample_words=draft.sample_words,
            sample_sentences=draft.sample_sentences,
            grounded=has_vocab,
            prompt_version=PROMPT_VERSION,
        )

    async def study(self, char: str) -> KanjiStudyOut:
        kanji = await self.content.get_kanji(char)
        if kanji is None:
            raise AppError("not_found", 404, "Kanji not found")
        vocab = await self.content.vocab_for_kanji(char, limit=3)
        rows = _vocab_rows(vocab)
        return KanjiStudyOut(
            char=kanji.char,
            on_yomi=list(kanji.on_yomi or []),
            kun_yomi=list(kanji.kun_yomi or []),
            primary_reading=_primary_reading(kanji),
            meaning_id=kanji.meaning_id,
            meaning_en=kanji.meaning_en,
            strokes=kanji.strokes,
            rows=rows,
        )

    async def explain(self, uid: uuid.UUID, char: str, *, ui_lang: str) -> KanjiExplainOut:
        # Shared, durable 7-day cache (doc 31 §7.5): the explanation depends only on shared content
        # (the glyph + its compounds), never on the caller, so it is keyed by (char, ui_lang) and
        # stored under a sentinel id — one cold LLM call serves every user across every device for
        # the TTL window. (The cold-call token cost is still metered to whoever triggers it.)
        key = f"kanji_explain:{char}:{ui_lang}:{PROMPT_VERSION}"
        cached = await self.cache.get(SHARED_EXPLAIN_UID, key)
        if cached is not None:
            return KanjiExplainOut.model_validate(cached).model_copy(update={"cached": True})

        await self.quota.pre_check(uid, "tokens")
        try:
            final = await self._graph.ainvoke(
                {"char": char, "ui_lang": ui_lang, "user_id": uid}
            )
        except AppError:
            raise  # e.g. 404 unknown glyph from load_context — pass through unchanged
        except Exception as exc:  # noqa: BLE001 — classify upstream failures into a clean envelope
            if is_rate_limited(exc):
                raise AppError("service_unavailable", 503, _BUSY) from exc
            raise

        # Tokens were spent whether or not the lesson passed — meter them before deciding.
        in_tok, out_tok = final.get("usage", (0, 0))
        await self.quota.record_tokens(
            uid,
            in_tok,
            out_tok,
            operation="kanji_explain",
            model=self.settings.gemini_model,
            meta={"char": char, "ui_lang": ui_lang, "attempts": final.get("attempts", 1)},
        )
        draft = final.get("draft")
        if draft is None or final.get("problems"):
            # A lesson that failed its checks twice is not shown and not cached (AC-001-1).
            raise AppError("service_unavailable", 503, _BUSY)

        out = self._assemble(draft, final["kanji_row"], has_vocab=bool(final["vocab"]))
        # Lazily enrich the content library: persist the generated samples so this kanji gains
        # stored examples for the SRS card + future explains. Best-effort — never break explain.
        try:
            await self.content.add_explain_examples(
                char,
                sample_words=out.sample_words,
                sample_sentences=out.sample_sentences,
                ui_lang=ui_lang,
            )
        except Exception:  # noqa: BLE001 — enrichment is a side benefit, not the response
            log.warning("explain example persistence failed for %s", char, exc_info=True)
        await self.cache.put(
            SHARED_EXPLAIN_UID,
            key,
            out.model_dump(mode="json"),
            self.settings.explain_cache_ttl_seconds,
        )
        return out

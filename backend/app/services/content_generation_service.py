"""Per-chapter content generation (doc 39).

Orchestrates one "Generate" run: read the chapter back from the ingested store (merge-back — **no
re-upload**, doc 40), ask the LLM for a structured batch, validate, **de-duplicate** against the
chapter's existing bank (doc 39 §6 / `exercise_dedup`), persist, and finalize the run with totals.

The LLM and the chapter-text source are **injected** so the orchestration is unit-testable without a
live model or vector store; the router wires the real implementations (factories at the bottom).
"""
from __future__ import annotations

import logging
import uuid
from collections.abc import Awaitable, Callable

from app.core.errors import AppError
from app.models import Chapter, Exercise, Source
from app.repositories.learning_repo import LearningRepo
from app.schemas.exercise import GeneratedExercise
from app.schemas.generation import GenerateParams, GenerationRunOut
from app.services.evidence_resolve import pick_source_for_page, primary_page_from_refs, resolve_evidence_refs
from app.services.exercise_dedup import fingerprint, plan_dedup
from app.services.exercise_validate import validate_exercise, scramble_word_bank

log = logging.getLogger(__name__)

ChapterText = Callable[[Chapter], Awaitable[str]]
# (items, (input_tokens, output_tokens))
ExerciseGenerator = Callable[
    [str, GenerateParams, int | None], Awaitable[tuple[list[GeneratedExercise], tuple[int, int]]]
]
# chapter → ingested material slices for this Bab (page-range sources for evidence resolve)
ChapterSources = Callable[[Chapter], Awaitable[list[Source]]]


def _missing_en(it: GeneratedExercise) -> list[str]:
    """EN-completeness errors when English is requested: the English explanation + sentence meaning
    + cue (where the type has one) must all be present, so an EN learner never sees a null field."""
    c = it.content or {}
    errs: list[str] = []
    if it.explanation_id and not it.explanation_en:
        errs.append("missing explanation_en (en requested)")
    if c.get("meaning_id") and not c.get("meaning_en"):
        errs.append("missing meaning_en (en requested)")
    if c.get("prompt_id") and not c.get("prompt_en"):
        errs.append("missing prompt_en (en requested)")
    if c.get("instruction_id") and not c.get("instruction_en"):
        errs.append("missing instruction_en (en requested)")
    # match_pairs ships the left column as the cue; an EN learner reads `left_en`, so every pair
    # needs it (the FE falls back to the Indonesian `left_id` otherwise — the bug this guards).
    pairs = c.get("pairs")
    if isinstance(pairs, list):
        for i, p in enumerate(pairs):
            if isinstance(p, dict) and p.get("left_id") and not p.get("left_en"):
                errs.append(f"missing pair[{i}].left_en (en requested)")
    return errs


class ContentGenerationService:
    def __init__(
        self,
        repo: LearningRepo,
        *,
        chapter_text: ChapterText,
        generator: ExerciseGenerator,
        model: str = "gemini",
        commit: Callable[[], Awaitable[None]] | None = None,
        prompt_version: str | None = None,
        quota: object | None = None,   # QuotaService | None — meters generation tokens when set
        chapter_sources: ChapterSources | None = None,
    ):
        self.repo = repo
        self.chapter_text = chapter_text
        self.generator = generator
        self.model = model
        self._commit = commit
        self.prompt_version = prompt_version
        self.quota = quota
        self.chapter_sources = chapter_sources

    async def _do_commit(self) -> None:
        if self._commit is not None:
            await self._commit()

    async def generate(
        self, chapter_id: uuid.UUID, params: GenerateParams, *, requested_by: uuid.UUID | None
    ) -> GenerationRunOut:
        chapter = await self.repo.get_chapter(chapter_id)
        if chapter is None:
            raise AppError("not_found", 404, "Chapter not found")

        run = await self.repo.create_run(
            chapter_id=chapter_id, params=params.model_dump(),
            requested_by=requested_by, model=self.model,
        )
        try:
            md = await self.chapter_text(chapter)
            raw_items, usage = await self.generator(md, params, chapter.chapter_no)
            in_tok, out_tok = usage

            # meter generation tokens against the requester (admin) — spent regardless of dedup
            if self.quota is not None and requested_by is not None and (in_tok or out_tok):
                await self.quota.record_tokens(  # type: ignore[attr-defined]
                    requested_by, in_tok, out_tok, operation="content_generation",
                    model=self.model, meta={"chapter_id": str(chapter_id)},
                )

            # 1. validation gate — drop malformed items (doc 39 §4)
            want_en = "en" in (params.langs or [])
            valid: list[GeneratedExercise] = []
            dropped = 0
            for it in raw_items:
                errs = validate_exercise(
                    it.type, it.content, it.grading,
                    explanation_id=it.explanation_id, explanation_en=it.explanation_en,
                    explanation_romaji=it.explanation_romaji,
                )
                # bilingual completeness: when EN is requested, a served item MUST carry the EN
                # explanation + meaning (and the EN cue where the type has one) — never a null in the
                # learner's chosen language (doc 38 §5.1).
                if want_en:
                    errs = [*errs, *_missing_en(it)]
                if errs:
                    dropped += 1
                    log.info("generation dropped invalid %s: %s", it.type, errs)
                    continue
                valid.append(it)

            # 2. dedup against the chapter's existing active bank (doc 39 §6)
            existing = await self.repo.active_exercises(chapter_id)
            plan = plan_dedup(
                [(v.type.value, v.content) for v in valid],
                [(e.type, e.content) for e in existing],
                mode=params.mode,
            )

            archived = 0
            if plan.batch_action == "replace_all":
                archived = await self.repo.archive_for_rebuild(chapter_id)
                await self.repo.abandon_lesson_sessions(chapter_id)
                base_pos = 0
            else:
                base_pos = len(existing)

            # attribute items back to a source slice; resolve LLM refs → chunk ids (doc 40).
            sources = await self.chapter_sources(chapter) if self.chapter_sources else []

            created = 0
            for n, idx in enumerate(plan.to_insert):
                it = valid[idx]
                content, grading = it.content, it.grading
                if it.type.value in ("build_sentence", "listen_choose"):
                    content, grading = scramble_word_bank(content, grading)
                refs = list(it.evidence_chunk_ids)
                page_hint = primary_page_from_refs(refs)
                source_id = pick_source_for_page(sources, page_hint)
                if source_id is None and len(sources) == 1:
                    source_id = sources[0].id
                evidence_ids, evidence_page = await resolve_evidence_refs(
                    refs, source_id=source_id,
                )
                await self.repo.add_exercise(Exercise(
                    chapter_id=chapter_id,
                    type=it.type.value,
                    skill=it.skill.value,
                    difficulty=it.difficulty,
                    position=base_pos + n,
                    content=content,
                    grading=grading,
                    fingerprint=fingerprint(it.type.value, content),
                    explanation_id=it.explanation_id,
                    explanation_en=it.explanation_en,
                    explanation_romaji=it.explanation_romaji,
                    evidence_chunk_ids=evidence_ids,
                    source_id=source_id,
                    page=evidence_page,
                    generation_run_id=run.id,
                    model=self.model,
                ))
                created += 1

            totals = {
                "generated": len(raw_items),
                "dropped_invalid": dropped,
                "created": created,
                "skipped_duplicate": len(valid) - created,
                "archived": archived,
                "batch_action": plan.batch_action,
                "dup_fraction": round(plan.dup_fraction, 3),
                "prompt_version": self.prompt_version,
                "input_tokens": in_tok,
                "output_tokens": out_tok,
            }
            await self.repo.finalize_run(run, status="done", totals=totals)
            await self._do_commit()
        except AppError:
            await self.repo.finalize_run(run, status="failed", error="app_error")
            await self._do_commit()
            raise
        except Exception as e:  # noqa: BLE001 — record the failure on the run, then re-raise
            await self.repo.finalize_run(run, status="failed", error=str(e)[:500])
            await self._do_commit()
            raise

        return GenerationRunOut(
            id=run.id, chapter_id=run.chapter_id, status=run.status, params=run.params,
            model=run.model, totals=run.totals, error=run.error,
            created_at=run.created_at, finished_at=run.finished_at,
        )


# ── real implementations the router wires (not exercised by unit tests) ──────────────────────

async def chapter_material(chapter_no: int, *, lang: str = "id") -> tuple[str, list[dict]]:
    """Reconstruct a chapter's grounding material via its **sources** (doc 40).

    We resolve `sources` by `lesson == chapter_no` in Postgres, then merge each back from the vector store by
    **source_id** — stable regardless of the chunk's `lesson` payload tag (which may differ). Returns
    (markdown, [{source_id, file_name, lesson, chunk_count}])."""
    from app.db.session import session_scope
    from app.repositories.source_repo import SourceRepo
    from app.services.merge_back_service import merge_back_source

    async with session_scope() as s:
        sources = await SourceRepo(s).by_lesson(chapter_no)
        meta = [(str(x.id), x.file_name, x.lesson) for x in sources]

    parts: list[str] = []
    per: list[dict] = []
    for sid, fname, lesson in meta:
        doc = await merge_back_source(sid, lang=lang)
        per.append({
            "source_id": sid, "file_name": fname, "lesson": lesson, "chunk_count": doc.chunk_count,
        })
        if doc.markdown:
            parts.append(f"# {fname}\n\n{doc.markdown}")
    return "\n\n".join(parts), per


async def merge_back_chapter_text(chapter: Chapter, *, lang: str = "id") -> str:
    """Grounding context for generation — the chapter's sources, merged (no re-upload)."""
    md, _ = await chapter_material(chapter.chapter_no, lang=lang)
    return md


async def llm_generate(
    md: str, params: GenerateParams, chapter_no: int | None = None,
) -> tuple[list[GeneratedExercise], tuple[int, int]]:
    """Real generator: multi-agent LangGraph (author → explain) with vocab context."""
    from app.services.generation_graph import run_generation

    return await run_generation(md, params, chapter_no=chapter_no)

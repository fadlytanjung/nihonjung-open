"""Per-item content improvement with an approve/reject gate (doc 41 §3/§4).

LLM `improve` does NOT mutate the bank directly — it stores a **proposed** revision. An admin then
**approves** (snapshot the prior state → apply the patch → bump version → set `edited=true`) or
**rejects** (close, content untouched). The LLM call is injected so the workflow is unit-testable.
"""
from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from app.core.errors import AppError
from app.models import Exercise, ExerciseRevision
from app.repositories.learning_repo import LearningRepo
from app.schemas.improve import ProposedPatch, RevisionOut
from app.services.exercise_dedup import fingerprint
from app.services.exercise_validate import repair_improved_item, validate_exercise

# (patch, (input_tokens, output_tokens))
ImproveLLM = Callable[..., Awaitable[tuple[ProposedPatch, tuple[int, int]]]]


def _rev_out(rev: ExerciseRevision) -> RevisionOut:
    return RevisionOut(
        id=rev.id, exercise_id=rev.exercise_id, version=rev.version, status=rev.status,
        change_kind=rev.change_kind, snapshot=rev.snapshot, instruction=rev.instruction,
        note=rev.note, created_at=rev.created_at, resolved_at=rev.resolved_at,
    )


def _item_dict(ex: Exercise) -> dict:
    return {
        "type": ex.type, "content": ex.content, "grading": ex.grading,
        "explanation_id": ex.explanation_id, "explanation_en": ex.explanation_en,
        "explanation_romaji": ex.explanation_romaji,
    }


def _merged(ex: Exercise, patch: ProposedPatch) -> dict:
    """The exercise as it would look if the patch were applied (for validation)."""
    content = dict(ex.content or {})
    if patch.content is not None:
        content = {**content, **patch.content}
    grading = dict(ex.grading or {})
    if patch.grading is not None:
        grading = {**grading, **patch.grading}
    content, grading = repair_improved_item(ex.type, content, grading)
    return {
        "content": content,
        "grading": grading,
        "explanation_id": patch.explanation_id if patch.explanation_id is not None else ex.explanation_id,
        "explanation_en": patch.explanation_en if patch.explanation_en is not None else ex.explanation_en,
        "explanation_romaji": patch.explanation_romaji
        if patch.explanation_romaji is not None else ex.explanation_romaji,
    }


class ImprovementService:
    def __init__(
        self,
        repo: LearningRepo,
        *,
        improve_llm: ImproveLLM,
        commit: Callable[[], Awaitable[None]] | None = None,
        quota: object | None = None,   # QuotaService | None — meters improve tokens when set
    ):
        self.repo = repo
        self.improve_llm = improve_llm
        self._commit = commit
        self.quota = quota

    async def _do_commit(self) -> None:
        if self._commit is not None:
            await self._commit()

    async def propose(
        self, exercise_id: uuid.UUID, *, instruction: str, regenerate: list[str],
        requested_by: uuid.UUID | None,
    ) -> RevisionOut:
        ex = await self.repo.get_exercise(exercise_id)
        if ex is None:
            raise AppError("not_found", 404, "Exercise not found")
        if ex.status == "archived":
            raise AppError("conflict", 409, "Cannot improve an archived exercise")
        if ex.status not in ("active", "flagged"):
            raise AppError("conflict", 409, f"Cannot improve exercise with status {ex.status}")
        from app.services.evidence_service import evidence_markdown_for_exercise

        evidence_md = await evidence_markdown_for_exercise(ex)
        patch, usage = await self.improve_llm(
            _item_dict(ex), instruction, regenerate, evidence_md=evidence_md,
        )
        in_tok, out_tok = usage
        if self.quota is not None and requested_by is not None and (in_tok or out_tok):
            await self.quota.record_tokens(  # type: ignore[attr-defined]
                requested_by, in_tok, out_tok, operation="exercise_improve",
                model="gemini", meta={"exercise_id": str(exercise_id)},
            )
        m = _merged(ex, patch)
        errs = validate_exercise(
            ex.type, m["content"], m["grading"],
            explanation_id=m["explanation_id"], explanation_en=m["explanation_en"],
            explanation_romaji=m["explanation_romaji"],
        )
        if errs:
            raise AppError("invalid_request", 422, "Proposed fix failed validation: " + "; ".join(errs))
        rev = await self.repo.add_revision(ExerciseRevision(
            exercise_id=ex.id, version=ex.version + 1, status="proposed",
            change_kind="ai_improve", snapshot=patch.model_dump(exclude_none=True),
            instruction=instruction, proposed_by=requested_by,
        ))
        await self._do_commit()
        return _rev_out(rev)

    async def approve(self, revision_id: uuid.UUID) -> RevisionOut:
        rev = await self.repo.get_revision(revision_id)
        if rev is None:
            raise AppError("not_found", 404, "Revision not found")
        if rev.status != "proposed":
            raise AppError("conflict", 409, f"Revision is {rev.status}, not proposed")
        ex = await self.repo.get_exercise(rev.exercise_id)
        if ex is None:
            raise AppError("not_found", 404, "Exercise not found")

        patch = ProposedPatch.model_validate(rev.snapshot)
        m = _merged(ex, patch)
        errs = validate_exercise(
            ex.type, m["content"], m["grading"],
            explanation_id=m["explanation_id"], explanation_en=m["explanation_en"],
            explanation_romaji=m["explanation_romaji"],
        )
        if errs:
            raise AppError("invalid_request", 422, "Cannot apply invalid fix: " + "; ".join(errs))

        # snapshot the PRIOR state for revert (history), then apply the patch.
        await self.repo.add_revision(ExerciseRevision(
            exercise_id=ex.id, version=ex.version, status="history",
            change_kind="ai_improve", snapshot=_item_dict(ex),
        ))
        ex.content = m["content"]
        ex.grading = m["grading"]
        ex.explanation_id = m["explanation_id"]
        ex.explanation_en = m["explanation_en"]
        ex.explanation_romaji = m["explanation_romaji"]
        ex.fingerprint = fingerprint(ex.type, ex.content)
        ex.version += 1
        ex.edited = True               # manual/approved fix is protected from regeneration
        ex.status = "active"
        rev.status = "applied"
        rev.resolved_at = datetime.now(UTC)
        await self.repo.resolve_open_feedback(ex.id)
        await self.repo.s.flush()
        await self._do_commit()
        return _rev_out(rev)

    async def reject(self, revision_id: uuid.UUID, *, note: str | None) -> RevisionOut:
        rev = await self.repo.get_revision(revision_id)
        if rev is None:
            raise AppError("not_found", 404, "Revision not found")
        if rev.status != "proposed":
            raise AppError("conflict", 409, f"Revision is {rev.status}, not proposed")
        rev.status = "rejected"
        rev.note = note
        rev.resolved_at = datetime.now(UTC)
        await self.repo.s.flush()
        await self._do_commit()
        return _rev_out(rev)


# ── real LLM improve (router wires this; not exercised by unit tests) ─────────────────────────
async def improve_llm_call(
    item: dict, instruction: str, regenerate: list[str], *, evidence_md: str = "",
) -> tuple[ProposedPatch, tuple[int, int]]:
    """Structured single-item improvement via the LLM provider (ADR-015), prompt template
    `app/prompts/exercise_improve.md`. Returns (patch, token usage)."""
    import json

    from app.prompts import render
    from app.providers.llm import LLMProvider, usage_from_raw

    prompt = render(
        "exercise_improve",
        type=item.get("type", ""),
        instruction=instruction,
        regenerate=", ".join(regenerate),
        item_json=json.dumps(item, ensure_ascii=False),
        evidence_md=evidence_md or "(no evidence chunks stored for this item)",
    )
    model = LLMProvider.structured(ProposedPatch, include_raw=True)
    result = await model.ainvoke(prompt)
    patch = result.get("parsed") if isinstance(result, dict) else result
    usage = usage_from_raw(result.get("raw")) if isinstance(result, dict) else (0, 0)
    return patch or ProposedPatch(), usage

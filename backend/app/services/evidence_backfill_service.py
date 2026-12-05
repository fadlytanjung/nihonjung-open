"""Re-resolve legacy exercise evidence refs (``page-N``) → chunk ids (doc 41)."""
from __future__ import annotations

import logging

from app.models.learning import Chapter
from app.repositories.learning_repo import LearningRepo
from app.repositories.source_repo import SourceRepo
from app.services.evidence_resolve import backfill_exercise_evidence, uuid_refs

log = logging.getLogger(__name__)


def _needs_backfill(refs: list[str]) -> bool:
    clean = [str(r) for r in refs if r]
    if not clean:
        return False
    resolved = uuid_refs(clean)
    return len(resolved) != len(clean)


class BackfillEvidenceResult:
    __slots__ = ("scanned", "updated", "skipped", "failed")

    def __init__(self, *, scanned: int, updated: int, skipped: int, failed: int):
        self.scanned = scanned
        self.updated = updated
        self.skipped = skipped
        self.failed = failed


async def backfill_chapter_evidence(
    chapter: Chapter,
    *,
    repo: LearningRepo,
    sources: SourceRepo,
) -> BackfillEvidenceResult:
    """Map every exercise in the chapter whose evidence is not yet chunk UUIDs."""
    slices = await sources.by_lesson(chapter.chapter_no)
    exercises = await repo.exercises_by_chapter(chapter.id, status=None)

    scanned = updated = skipped = failed = 0
    for ex in exercises:
        scanned += 1
        refs = list(ex.evidence_chunk_ids or [])
        if not _needs_backfill(refs):
            skipped += 1
            continue
        try:
            ids, page, source_id = await backfill_exercise_evidence(
                refs,
                page=ex.page,
                source_id=ex.source_id,
                sources=slices,
            )
            if not ids or len(uuid_refs(ids)) != len(ids):
                failed += 1
                log.info(
                    "evidence backfill unresolved exercise=%s refs=%s page=%s source=%s",
                    ex.id, refs, ex.page, ex.source_id,
                )
                continue
            ex.evidence_chunk_ids = ids
            if source_id is not None:
                ex.source_id = source_id
            if page is not None:
                ex.page = page
            updated += 1
        except Exception:  # noqa: BLE001 — one bad row must not abort the batch
            failed += 1
            log.warning("evidence backfill failed exercise=%s", ex.id, exc_info=True)

    return BackfillEvidenceResult(
        scanned=scanned, updated=updated, skipped=skipped, failed=failed,
    )

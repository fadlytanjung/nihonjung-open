"""Fetch evidence chunks for admin review + LLM improve grounding (doc 41 §3.2).

``evidence_chunk_ids`` should hold chunk UUIDs (`chunks.id`) (resolved at generation persist). Legacy rows
may still store informal page refs (`page-33`); we also fall back to the exercise ``page`` column.
"""
from __future__ import annotations

import logging
import uuid

from app.core.config import get_settings
from app.models.learning import Exercise
from app.repositories.vector_repo import VectorRepo
from app.schemas.feedback import EvidenceChunkOut, ExerciseEvidenceOut
from app.services.evidence_resolve import (
    chunk_indices_from_refs,
    pages_from_refs,
    uuid_refs,
)
from app.services.merge_back_service import _order_key

log = logging.getLogger(__name__)


def _vector() -> VectorRepo:
    return VectorRepo()


def _pages_from_evidence(evidence: list[str], *, page: int | None) -> list[int]:
    return pages_from_refs(evidence, page=page)


def _chunk_indices_from_evidence(evidence: list[str]) -> set[int]:
    return chunk_indices_from_refs(evidence)


def _uuid_ids(ids: list[str]) -> list[str]:
    return uuid_refs(ids)


def _dedupe_rows(rows: list[dict]) -> list[dict]:
    seen: set[str] = set()
    out: list[dict] = []
    for row in rows:
        rid = str(row.get("id", ""))
        if not rid or rid in seen:
            continue
        seen.add(rid)
        out.append(row)
    return out


def _filter_by_chunk_index(rows: list[dict], indices: set[int]) -> list[dict]:
    if not indices:
        return rows
    matched = []
    for r in rows:
        idx = (r.get("payload") or {}).get("chunk_index")
        if idx is not None and int(idx) in indices:
            matched.append(r)
    return matched or rows


def _chunk_rows_to_markdown(rows: list[dict]) -> tuple[list[EvidenceChunkOut], str]:
    sorted_rows = sorted(rows, key=lambda r: _order_key(r.get("payload") or {}))
    chunks: list[EvidenceChunkOut] = []
    parts: list[str] = []
    for row in sorted_rows:
        payload = row.get("payload") or {}
        md = (payload.get("md") or payload.get("text") or "").strip()
        chunk = EvidenceChunkOut(
            id=str(row.get("id", "")),
            page=payload.get("page"),
            section_path=list(payload.get("section_path") or []),
            md=md,
        )
        chunks.append(chunk)
        if not md:
            continue
        header = f"--- evidence {chunk.id}"
        if chunk.page is not None:
            header += f" · page {chunk.page}"
        if chunk.section_path:
            header += f" · {' › '.join(chunk.section_path)}"
        header += " ---"
        parts.append(f"{header}\n{md}")
    return chunks, "\n\n".join(parts).strip()


async def _scroll_related_pages(
    vector: VectorRepo, *, source_id: uuid.UUID, pages: list[int],
) -> list[dict]:
    """Fetch only the material page(s) tied to the exercise — not the whole chapter."""
    s = get_settings()
    rows: list[dict] = []
    for page in pages:
        rows.extend(await vector.scroll_chunks(
            owner_id=s.dev_owner_id,
            source_id=str(source_id),
            page_from=page,
            page_to=page,
        ))
    return rows


async def evidence_for_exercise(exercise: Exercise) -> ExerciseEvidenceOut:
    evidence = [str(i) for i in (exercise.evidence_chunk_ids or []) if i]
    if not evidence and exercise.page is None and not exercise.source_id:
        return ExerciseEvidenceOut(exercise_id=exercise.id, chunks=[], markdown="")

    vector = _vector()
    rows: list[dict] = []
    try:
        uuid_ids = _uuid_ids(evidence)
        if uuid_ids:
            rows.extend(await vector.retrieve_by_ids(uuid_ids))

        pages = _pages_from_evidence(evidence, page=exercise.page)
        if exercise.source_id and (pages or exercise.page is not None):
            scroll_pages = pages or ([exercise.page] if exercise.page is not None else [])
            rows.extend(await _scroll_related_pages(
                vector, source_id=exercise.source_id, pages=scroll_pages,
            ))

        rows = _filter_by_chunk_index(_dedupe_rows(rows), _chunk_indices_from_evidence(evidence))
    except Exception as e:  # noqa: BLE001 — vector store down / bad ids must not 500 the admin UI
        log.warning("evidence lookup failed for exercise %s: %s", exercise.id, e)
        rows = []
    finally:
        await vector.close()

    chunks, markdown = _chunk_rows_to_markdown(rows)
    return ExerciseEvidenceOut(exercise_id=exercise.id, chunks=chunks, markdown=markdown)


async def evidence_markdown_for_exercise(exercise: Exercise) -> str:
    return (await evidence_for_exercise(exercise)).markdown

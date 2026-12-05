"""Resolve LLM evidence references to chunk ids + PDF page (doc 38/39/40).

Generation grounding uses merge-back markdown (`--- page N ---` markers). The LLM often cites
informal refs (`page 9`, `page-33`, chunk_index integers) instead of chunk UUIDs. At persist we
map those refs to real point ids when `source_id` is known; `page` stores the primary PDF page for
admin deep-links and page-scoped evidence scroll.
"""
from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Awaitable, Callable

from app.core.config import get_settings
from app.repositories.vector_repo import VectorRepo

log = logging.getLogger(__name__)

# Matches merge-back markers (`--- page 33 ---`) and common LLM variants (`page-33`, `page33`).
_PAGE_RE = re.compile(r"page[\s\-_]*(\d+)", re.IGNORECASE)
_INDEX_RE = re.compile(r"^\d+$")


def parse_page_from_ref(ref: str) -> int | None:
    m = _PAGE_RE.search(str(ref))
    return int(m.group(1)) if m else None


def primary_page_from_refs(refs: list[str]) -> int | None:
    for ref in refs:
        page = parse_page_from_ref(ref)
        if page is not None:
            return page
    return None


def pages_from_refs(refs: list[str], *, page: int | None = None) -> list[int]:
    pages: list[int] = []
    if page is not None:
        pages.append(page)
    for ref in refs:
        p = parse_page_from_ref(ref)
        if p is not None and p not in pages:
            pages.append(p)
    return pages


def chunk_indices_from_refs(refs: list[str]) -> set[int]:
    return {int(str(ref).strip()) for ref in refs if _INDEX_RE.match(str(ref).strip())}


def uuid_refs(refs: list[str]) -> list[str]:
    out: list[str] = []
    for raw in refs:
        try:
            out.append(str(uuid.UUID(str(raw))))
        except ValueError:
            continue
    return out


def pick_source_for_page(sources: list, page: int | None) -> uuid.UUID | None:
    """Map an absolute PDF page to the ingested slice that owns it (doc 40).

    Module chapters are split into multiple ``sources`` (page ranges). Generation must attribute
    each exercise to the slice that contains its evidence page so a chunk scroll can resolve
    ``page N`` / ``chunk_index`` refs to real point ids.
    """
    if not sources:
        return None
    if len(sources) == 1:
        return sources[0].id
    if page is None:
        return None
    hits = [
        s for s in sources
        if s.page_start is not None and s.page_end is not None
        and int(s.page_start) <= page <= int(s.page_end)
    ]
    if len(hits) == 1:
        return hits[0].id
    return None


ScrollPages = Callable[[uuid.UUID, list[int]], Awaitable[list[dict]]]


async def _default_scroll(source_id: uuid.UUID, pages: list[int]) -> list[dict]:
    s = get_settings()
    vector = VectorRepo()
    rows: list[dict] = []
    try:
        for page in pages:
            rows.extend(await vector.scroll_chunks(
                owner_id=s.dev_owner_id,
                source_id=str(source_id),
                page_from=page,
                page_to=page,
            ))
    finally:
        await vector.close()
    return rows


def _dedupe_ids(ids: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for i in ids:
        if i and i not in seen:
            seen.add(i)
            out.append(i)
    return out


def _filter_rows_by_chunk_index(rows: list[dict], indices: set[int]) -> list[dict]:
    if not indices:
        return rows
    matched = []
    for r in rows:
        idx = (r.get("payload") or {}).get("chunk_index")
        if idx is not None and int(idx) in indices:
            matched.append(r)
    return matched or rows


async def resolve_evidence_refs(
    refs: list[str],
    *,
    source_id: uuid.UUID | None,
    scroll_pages: ScrollPages | None = None,
) -> tuple[list[str], int | None]:
    """Map LLM refs → (chunk ids, primary page).

    When ``source_id`` is set and refs mention a page or chunk_index, scroll the chunks for that slice.
    On lookup failure we still return a parsed ``page`` so admin UI can merge-back by page.
    """
    clean = [str(r) for r in refs if r]
    if not clean:
        return [], None

    page = primary_page_from_refs(clean)
    known_uuids = uuid_refs(clean)
    indices = chunk_indices_from_refs(clean)

    if source_id is None:
        return _dedupe_ids(known_uuids or clean), page

    pages = pages_from_refs(clean, page=page)
    if not pages and not indices and known_uuids:
        return _dedupe_ids(known_uuids), page

    if not pages and not indices:
        return _dedupe_ids(known_uuids or clean), page

    scroll = scroll_pages or _default_scroll
    try:
        rows = await scroll(source_id, pages) if pages else []
        rows = _filter_rows_by_chunk_index(rows, indices)
        resolved_ids = [str(r["id"]) for r in rows if r.get("id")]
        if resolved_ids:
            resolved_page = page
            if resolved_page is None:
                payload_pages = [
                    (r.get("payload") or {}).get("page")
                    for r in rows
                    if (r.get("payload") or {}).get("page") is not None
                ]
                resolved_page = payload_pages[0] if payload_pages else None
            return _dedupe_ids(resolved_ids), resolved_page
    except Exception as e:  # noqa: BLE001 — vector store down must not fail generation
        log.warning("evidence resolve failed for source %s refs %s: %s", source_id, clean, e)

    return _dedupe_ids(known_uuids or clean), page


async def backfill_exercise_evidence(
    refs: list[str],
    *,
    page: int | None,
    source_id: uuid.UUID | None,
    sources: list,
    scroll_pages: ScrollPages | None = None,
) -> tuple[list[str], int | None, uuid.UUID | None]:
    """Re-resolve legacy ``page-N`` refs on an existing exercise to chunk ids."""
    clean = [str(r) for r in refs if r]
    if not clean:
        return [], page, source_id
    resolved_uuids = uuid_refs(clean)
    if resolved_uuids and len(resolved_uuids) == len(clean):
        return resolved_uuids, page, source_id
    page_hint = page or primary_page_from_refs(clean)
    sid = source_id or pick_source_for_page(sources, page_hint)
    ids, resolved_page = await resolve_evidence_refs(
        clean, source_id=sid, scroll_pages=scroll_pages,
    )
    return ids, resolved_page or page_hint, sid or source_id

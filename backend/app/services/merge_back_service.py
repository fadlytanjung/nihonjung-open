"""Merge-back: reconstruct full page/chapter markdown from the mergeable chunk store (doc 40).

We never re-read the source PDF — every chunk payload carries `md` + `chunk_index` + `page` +
`section_path` (ADR-014), so a coherent document is a scroll + sort + join. This is the full-context
input the chapter generator (doc 39) needs (a truncated chunk grounds the LLM poorly), and it backs
the reader (FE 17)."""
from app.core.config import get_settings
from app.repositories.vector_repo import VectorRepo
from app.schemas.merge_back import MergeBlock, MergedMarkdownOut


def _order_key(p: dict) -> tuple[int, int]:
    # Absolute PDF page first (orders across a chapter's multiple page-range files), then the
    # per-source document order. Missing page sinks to the front deterministically.
    page = p.get("page")
    return (page if page is not None else -1, int(p.get("chunk_index") or 0))


def stitch(payloads: list[dict]) -> tuple[str, list[MergeBlock]]:
    """Sort chunks into document order and join their markdown, inserting page markers and section
    headings on transitions. Pure + unit-testable (no I/O)."""
    rows = sorted(payloads, key=_order_key)
    parts: list[str] = []
    blocks: list[MergeBlock] = []
    cur_page: object = object()  # sentinel so the first real page always emits a marker
    cur_section: list[str] = []
    for p in rows:
        page = p.get("page")
        if page != cur_page:
            parts.append(f"--- page {page} ---" if page is not None else "---")
            cur_page = page
        section = list(p.get("section_path") or [])
        if section and section != cur_section:
            parts.append(f"## {' › '.join(section)}")
            cur_section = section
        md = (p.get("md") or p.get("text") or "").strip()
        if md:
            parts.append(md)
        blocks.append(MergeBlock(
            chunk_index=p.get("chunk_index"),
            page=page,
            section_path=section,
            content_type=p.get("content_type"),
            md=p.get("md") or "",
            table_html=p.get("table_html"),
        ))
    return "\n\n".join(parts).strip(), blocks


def _payloads(rows: list[dict]) -> list[dict]:
    return [r["payload"] for r in rows if r.get("payload")]


def _to_out(payloads: list[dict], *, source_id: str | None, lesson: int | None,
            lang: str | None) -> MergedMarkdownOut:
    markdown, blocks = stitch(payloads)
    pages = [b.page for b in blocks if b.page is not None]
    file_name = next((p.get("file_name") for p in payloads if p.get("file_name")), None)
    return MergedMarkdownOut(
        source_id=source_id,
        lesson=lesson,
        file_name=file_name,
        lang=lang,
        page_from=min(pages) if pages else None,
        page_to=max(pages) if pages else None,
        chunk_count=len(payloads),
        markdown=markdown,
        blocks=blocks,
    )


async def merge_back_source(
    source_id: str, *, lang: str | None = None,
    page_from: int | None = None, page_to: int | None = None,
) -> MergedMarkdownOut:
    """Reconstruct one ingested source file (optionally a page range) into a single markdown doc."""
    s = get_settings()
    vector = VectorRepo()
    try:
        rows = await vector.scroll_chunks(
            owner_id=s.dev_owner_id, source_id=source_id, lang=lang,
            page_from=page_from, page_to=page_to,
        )
    finally:
        await vector.close()
    return _to_out(_payloads(rows), source_id=source_id, lesson=None, lang=lang)


async def merge_back_chapter(lesson: int, *, lang: str | None = None) -> MergedMarkdownOut:
    """Reconstruct a whole chapter (Bab = `lesson`) by stitching every source chunk tagged with that
    lesson, ordered by absolute page then chunk order — the full-context input for generation."""
    s = get_settings()
    vector = VectorRepo()
    try:
        rows = await vector.scroll_chunks(owner_id=s.dev_owner_id, lesson=lesson, lang=lang)
    finally:
        await vector.close()
    return _to_out(_payloads(rows), source_id=None, lesson=lesson, lang=lang)

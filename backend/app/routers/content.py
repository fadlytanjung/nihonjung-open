"""Merge-back: full page/chapter markdown reconstructed from the chunk store (doc 40).

Reads the dev owner's corpus through the mandatory shared/owner visibility filter in the repo."""
from fastapi import APIRouter, Query

from app.core.deps import CurrentUserDep
from app.schemas.merge_back import MergedMarkdownOut
from app.services.merge_back_service import merge_back_chapter, merge_back_source

router = APIRouter(tags=["content"])


@router.get("/sources/{source_id}/markdown", response_model=MergedMarkdownOut)
async def source_markdown(
    source_id: str,
    user: CurrentUserDep,
    lang: str | None = Query(None),               # "id" | "en"; None == any language
    page_from: int | None = Query(None, ge=1),
    page_to: int | None = Query(None, ge=1),
) -> MergedMarkdownOut:
    _ = user  # auth gate — material markdown is shared content
    return await merge_back_source(source_id, lang=lang, page_from=page_from, page_to=page_to)


@router.get("/chapters/{lesson}/markdown", response_model=MergedMarkdownOut)
async def chapter_markdown(
    lesson: int,
    user: CurrentUserDep,
    lang: str | None = Query(None),
) -> MergedMarkdownOut:
    _ = user  # auth gate — material markdown is shared content
    """Stitch every source chunk tagged with this chapter (Bab = lesson) into one document — the
    full-context input the generator needs."""
    return await merge_back_chapter(lesson, lang=lang)

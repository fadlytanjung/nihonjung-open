import asyncio
import logging
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_role
from app.db.session import get_session
from app.repositories.source_repo import SourceRepo
from app.schemas.ingest import SourceView, UploadAccepted
from app.services.ingestion_service import IngestValidationError, prepare_source, run_ingestion

log = logging.getLogger(__name__)
# Ingestion triggers metered parser/embedding cost — admin-only (cost defense, doc 12).
# Local scripts authenticate with a minted dev-owner token (scripts/mint_dev_token.py).
router = APIRouter(
    prefix="/ingest", tags=["ingest"], dependencies=[Depends(require_role("admin"))]
)

_TASKS: set[asyncio.Task] = set()  # strong refs so background tasks aren't GC'd


@router.post("/upload", status_code=202, response_model=UploadAccepted)
async def upload(
    file: UploadFile = File(...),
    page_start: int | None = Form(default=None),
    page_end: int | None = Form(default=None),
    lesson: int | None = Form(default=None),
    source_lang: str | None = Form(default=None),       # language of the materials (default "id")
    translate_to: str | None = Form(default=None),      # comma-separated extra langs, e.g. "en"
):
    data = await file.read()
    targets = [x.strip() for x in (translate_to or "").split(",") if x.strip()]
    try:
        source_id, should_ingest = await prepare_source(
            file_bytes=data, original_name=file.filename or "upload",
            mime=file.content_type or "application/octet-stream",
            page_start=page_start, page_end=page_end, lesson=lesson,
            source_lang=source_lang, translate_to=targets,
        )
    except IngestValidationError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e

    # identical file already ingested -> reuse it, run nothing (no parser/embed/multimodal cost)
    if not should_ingest:
        return UploadAccepted(source_id=str(source_id), status="duplicate")

    # non-blocking: ingestion runs on the event loop; other requests are unaffected
    task = asyncio.create_task(run_ingestion(source_id))
    _TASKS.add(task)
    task.add_done_callback(_TASKS.discard)
    return UploadAccepted(source_id=str(source_id))


@router.get("/sources")
async def list_sources(session: AsyncSession = Depends(get_session)):
    rows = await SourceRepo(session).list_recent()
    return {"items": [_view(s) for s in rows]}


@router.get("/sources/{source_id}", response_model=SourceView)
async def get_source(source_id: str, session: AsyncSession = Depends(get_session)):
    s = await SourceRepo(session).get(uuid.UUID(source_id))
    if s is None:
        raise HTTPException(status_code=404, detail="not found")
    return _view(s)


def _view(s) -> SourceView:
    return SourceView(
        id=str(s.id), file_name=s.file_name, original_name=s.original_name,
        page_start=s.page_start, page_end=s.page_end, lesson=s.lesson, status=s.status,
        chunk_count=s.chunk_count, page_count=s.page_count, cache_hit=s.cache_hit,
        error=s.error, ingested_at=s.ingested_at,
    )

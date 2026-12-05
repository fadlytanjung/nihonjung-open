"""Admin: chapter registry + per-chapter content generation (docs 38/39). Admin-guarded.

Generation runs **inline** for now (admin, low volume); moving it to a background job/202 is a
follow-up (doc 39 §3). It reads the chapter back from the ingested store (merge-back) — no
re-upload — and de-duplicates before inserting (doc 39 §6)."""
import asyncio
import uuid
from typing import Any
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, File, UploadFile

from app.core.config import get_settings
from app.core.deps import CurrentUserDep, SessionDep, require_role
from app.core.errors import AppError
from app.providers.storage import GcsStorage
from app.models import Source
from app.models.learning import Chapter, Exercise
from app.repositories.learning_repo import LearningRepo
from app.repositories.source_repo import SourceRepo
from app.schemas.exercise import ExerciseAdminOut, ExercisePage
from app.schemas.generation import (
    BackfillEvidenceOut,
    ChapterAdminOut,
    ChapterIn,
    ChapterMaterialOut,
    ChapterOut,
    GenerateParams,
    GenerationRunOut,
    MaterialSource,
)
from app.schemas.feedback import (
    ExerciseEvidenceOut,
    FeedbackAdminOut,
    FeedbackExerciseSummary,
    FeedbackPage,
    ValidateFeedbackIn,
)
from app.schemas.improve import ImproveIn, RejectIn, RevisionOut
from app.schemas.staged import (
    ProcessIn,
    ProcessOut,
    SignedUrlOut,
    SourceAdminOut,
    SourcePage,
    SourcePayloadIn,
    SourcePayloadOut,
    StagedOriginalOut,
    StagedOriginalPage,
    StagedSliceOut,
    StagedUploadOut,
)
from app.services.content_generation_service import (
    ContentGenerationService,
    chapter_material,
    llm_generate,
    merge_back_chapter_text,
)
from app.services.improvement_service import ImprovementService, improve_llm_call
from app.services.evidence_backfill_service import backfill_chapter_evidence
from app.services.evidence_service import evidence_for_exercise
from app.services.ingestion_service import IngestValidationError, prepare_source, run_ingestion
from app.services.quota_service import QuotaService
from app.services.admin_realtime import emit_source_status
from app.services.chapter_title_service import title_en_from_title_id
from app.services.staged_upload_service import StagedUploadService

router = APIRouter(tags=["admin-content"], dependencies=[Depends(require_role("admin"))])

_INGEST_TASKS: set[asyncio.Task] = set()   # strong refs so background ingestion isn't GC'd


def _schedule_ingest(source_id: uuid.UUID) -> None:
    task = asyncio.create_task(run_ingestion(source_id))
    _INGEST_TASKS.add(task)
    task.add_done_callback(_INGEST_TASKS.discard)


def _chapter_out(ch) -> ChapterOut:
    return ChapterOut(
        id=ch.id, level=ch.level, chapter_no=ch.chapter_no, title_id=ch.title_id,
        title_en=ch.title_en, order_index=ch.order_index, status=ch.status,
    )


@router.post("/admin/chapters", response_model=ChapterOut)
async def register_chapter(body: ChapterIn, session: SessionDep) -> ChapterOut:
    """Get-or-create the chapter row for (level, chapter_no)."""
    repo = LearningRepo(session)
    existing = await repo.chapter_by_level_no(body.level, body.chapter_no)
    if existing is not None:
        if body.title_en is None and existing.title_en is None and body.title_id:
            en = await title_en_from_title_id(body.title_id)
            if en:
                existing.title_en = en
                await session.commit()
        return _chapter_out(existing)
    title_en = body.title_en
    if title_en is None and body.title_id:
        title_en = await title_en_from_title_id(body.title_id)
    ch = await repo.create_chapter(
        level=body.level, chapter_no=body.chapter_no, title_id=body.title_id,
        title_en=title_en, order_index=body.order_index or body.chapter_no,
    )
    await session.commit()
    return _chapter_out(ch)


@router.post("/admin/chapters/{chapter_id}/autofill-title-en", response_model=ChapterOut)
async def autofill_chapter_title_en(chapter_id: uuid.UUID, session: SessionDep) -> ChapterOut:
    """Backfill `title_en` from `title_id` when missing (LLM, best-effort)."""
    repo = LearningRepo(session)
    ch = await repo.get_chapter(chapter_id)
    if ch is None:
        raise AppError("not_found", 404, "Chapter not found")
    if not (ch.title_id or "").strip():
        raise AppError("invalid_request", 422, "Set title_id before autofill")
    title_id = (ch.title_id or "").strip()
    if ch.title_en is None:
        en = await title_en_from_title_id(title_id)
        if en:
            ch.title_en = en
    await session.commit()
    return _chapter_out(ch)


@router.post("/admin/chapters/{chapter_id}/generate", response_model=GenerationRunOut)
async def generate(
    chapter_id: uuid.UUID, body: GenerateParams, session: SessionDep, user: CurrentUserDep,
) -> GenerationRunOut:
    from app.services.generation_graph import prompt_version

    settings = get_settings()

    async def _chapter_sources(ch) -> list[Source]:
        return await SourceRepo(session).by_lesson(ch.chapter_no)

    svc = ContentGenerationService(
        LearningRepo(session),
        chapter_text=merge_back_chapter_text,
        generator=llm_generate,
        model=settings.gemini_model,
        commit=session.commit,
        prompt_version=prompt_version(),
        quota=QuotaService(session, settings),
        chapter_sources=_chapter_sources,
    )
    return await svc.generate(chapter_id, body, requested_by=user.id)


@router.post("/admin/chapters/{chapter_id}/backfill-evidence", response_model=BackfillEvidenceOut)
async def backfill_chapter_evidence_route(
    chapter_id: uuid.UUID, session: SessionDep,
) -> BackfillEvidenceOut:
    """Re-resolve legacy ``page-N`` evidence refs on all exercises → chunk ids."""
    repo = LearningRepo(session)
    ch = await repo.get_chapter(chapter_id)
    if ch is None:
        raise AppError("not_found", 404, "Chapter not found")
    result = await backfill_chapter_evidence(ch, repo=repo, sources=SourceRepo(session))
    await session.commit()
    return BackfillEvidenceOut(
        scanned=result.scanned,
        updated=result.updated,
        skipped=result.skipped,
        failed=result.failed,
    )


@router.get("/admin/generation-runs/{run_id}", response_model=GenerationRunOut)
async def get_run(run_id: uuid.UUID, session: SessionDep) -> GenerationRunOut:
    run = await LearningRepo(session).get_run(run_id)
    if run is None:
        raise AppError("not_found", 404, "Run not found")
    return GenerationRunOut(
        id=run.id, chapter_id=run.chapter_id, status=run.status, params=run.params,
        model=run.model, totals=run.totals, error=run.error,
        created_at=run.created_at, finished_at=run.finished_at,
    )


# ── read endpoints (review the generated bank) ───────────────────────────────────────────────

def _exercise_admin_out(ex) -> ExerciseAdminOut:
    return ExerciseAdminOut(
        id=ex.id, chapter_id=ex.chapter_id, type=ex.type, skill=ex.skill,
        difficulty=ex.difficulty, position=ex.position, content=ex.content, grading=ex.grading,
        explanation_id=ex.explanation_id, explanation_en=ex.explanation_en,
        explanation_romaji=ex.explanation_romaji, evidence_chunk_ids=list(ex.evidence_chunk_ids or []),
        source_id=ex.source_id, page=ex.page, status=ex.status, edited=ex.edited, version=ex.version,
    )


def _revision_out(rev) -> RevisionOut:
    return RevisionOut(
        id=rev.id, exercise_id=rev.exercise_id, version=rev.version, status=rev.status,
        change_kind=rev.change_kind, snapshot=rev.snapshot, instruction=rev.instruction,
        note=rev.note, created_at=rev.created_at, resolved_at=rev.resolved_at,
    )


def _feedback_exercise(ex: Exercise, ch: Chapter | None = None) -> FeedbackExerciseSummary:
    return FeedbackExerciseSummary(
        id=ex.id, chapter_id=ex.chapter_id,
        chapter_no=ch.chapter_no if ch else None,
        chapter_title=ch.title_id if ch else None,
        type=ex.type, position=ex.position, content=ex.content or {}, grading=ex.grading or {},
        explanation_id=ex.explanation_id, explanation_en=ex.explanation_en,
        explanation_romaji=ex.explanation_romaji,
        evidence_chunk_ids=list(ex.evidence_chunk_ids or []),
        source_id=ex.source_id, page=ex.page, status=ex.status, edited=ex.edited,
    )


def _feedback_out(row, ex, ch, user) -> FeedbackAdminOut:
    return FeedbackAdminOut(
        id=row.id, exercise_id=row.exercise_id, user_id=row.user_id,
        user_email=getattr(user, "email", None) if user else None,
        vote=row.vote, reason=row.reason, comment=row.comment, lang=row.lang,
        status=row.status, created_at=row.created_at,
        exercise=_feedback_exercise(ex, ch),
    )


def _chapter_admin_out(c, count: int, material_count: int = 0) -> ChapterAdminOut:
    return ChapterAdminOut(
        id=c.id, level=c.level, chapter_no=c.chapter_no, title_id=c.title_id,
        title_en=c.title_en, order_index=c.order_index, status=c.status, exercise_count=count,
        material_source_count=material_count,
    )


def _source_admin_out(s) -> SourceAdminOut:
    mime = s.mime_type or ""
    return SourceAdminOut(
        id=s.id, file_name=s.file_name, original_name=s.original_name, mime_type=s.mime_type,
        lesson=s.lesson, jlpt=s.jlpt, status=s.status, chunk_count=s.chunk_count,
        page_count=s.page_count, page_start=s.page_start, page_end=s.page_end,
        has_file=bool(s.gcs_path), is_image=mime.startswith("image/"),
    )


@router.get("/admin/chapters", response_model=list[ChapterAdminOut])
async def list_chapters(session: SessionDep) -> list[ChapterAdminOut]:
    repo = LearningRepo(session)
    chapters = await repo.list_chapters()
    counts = await repo.active_exercise_counts()
    materials = await SourceRepo(session).material_source_counts()
    return [
        _chapter_admin_out(c, counts.get(c.id, 0), materials.get(c.chapter_no, 0))
        for c in chapters
    ]


@router.get("/admin/chapters/{chapter_id}", response_model=ChapterAdminOut)
async def get_chapter(chapter_id: uuid.UUID, session: SessionDep) -> ChapterAdminOut:
    repo = LearningRepo(session)
    ch = await repo.get_chapter(chapter_id)
    if ch is None:
        raise AppError("not_found", 404, "Chapter not found")
    counts = await repo.active_exercise_counts()
    materials = await SourceRepo(session).material_source_counts()
    return _chapter_admin_out(ch, counts.get(ch.id, 0), materials.get(ch.chapter_no, 0))


async def _resolve_publish(
    repo: LearningRepo, chapter_id: uuid.UUID, *, publish: bool,
) -> tuple[Any, int]:
    """Publish/unpublish a chapter. A chapter is publishable only with ≥1 active exercise.

    Returns (chapter, active_exercise_count); raises 404 if missing, 422 if publishing empty.
    """
    ch = await repo.get_chapter(chapter_id)
    if ch is None:
        raise AppError("not_found", 404, "Chapter not found")
    count = (await repo.active_exercise_counts()).get(ch.id, 0)
    if publish and count == 0:
        raise AppError("invalid_request", 422, "Tambah minimal satu soal sebelum publish")
    updated = await repo.set_chapter_status(chapter_id, "published" if publish else "draft")
    return updated or ch, count


@router.post("/admin/chapters/{chapter_id}/publish", response_model=ChapterAdminOut)
async def publish_chapter(chapter_id: uuid.UUID, session: SessionDep) -> ChapterAdminOut:
    """Mark a chapter published (visible to learners). 422 unless it has ≥1 active exercise."""
    repo = LearningRepo(session)
    ch, count = await _resolve_publish(repo, chapter_id, publish=True)
    await session.commit()
    materials = await SourceRepo(session).material_source_counts()
    return _chapter_admin_out(ch, count, materials.get(ch.chapter_no, 0))


@router.post("/admin/chapters/{chapter_id}/unpublish", response_model=ChapterAdminOut)
async def unpublish_chapter(chapter_id: uuid.UUID, session: SessionDep) -> ChapterAdminOut:
    """Return a chapter to draft (hidden from learners)."""
    repo = LearningRepo(session)
    ch, count = await _resolve_publish(repo, chapter_id, publish=False)
    await session.commit()
    materials = await SourceRepo(session).material_source_counts()
    return _chapter_admin_out(ch, count, materials.get(ch.chapter_no, 0))


@router.get("/admin/sources", response_model=SourcePage)
async def list_admin_sources(
    session: SessionDep, q: str | None = None, limit: int = 20, offset: int = 0,
    file_type: str | None = "pdf",
) -> SourcePage:
    rows, total = await SourceRepo(session).list_page(
        q=q, limit=limit, offset=offset, file_type=file_type,
    )
    return SourcePage(items=[_source_admin_out(s) for s in rows], total=total)


@router.get("/admin/sources/{source_id}", response_model=SourceAdminOut)
async def get_admin_source(source_id: uuid.UUID, session: SessionDep) -> SourceAdminOut:
    """Single source status/chunk_count — used to poll background ingestion after /process."""
    src = await SourceRepo(session).get(source_id)
    if src is None:
        raise AppError("not_found", 404, "Source not found")
    return _source_admin_out(src)


@router.post("/admin/sources/{source_id}/reingest", response_model=SourceAdminOut)
async def reingest_source(source_id: uuid.UUID, session: SessionDep) -> SourceAdminOut:
    """Re-queue ingestion (e.g. after a transient Gemini 429). Idempotent for ready sources."""
    src = await SourceRepo(session).get(source_id)
    if src is None or src.kind != "material":
        raise AppError("not_found", 404, "Source not found")
    src.status, src.error = "pending", None
    await session.commit()
    await emit_source_status(src)
    _schedule_ingest(source_id)
    return _source_admin_out(src)


@router.get("/admin/sources/{source_id}/signed-url", response_model=SignedUrlOut)
async def source_signed_url(source_id: uuid.UUID, session: SessionDep) -> SignedUrlOut:
    """Short-lived signed GCS URL for previewing a source file (fetched only on demand)."""
    src = await SourceRepo(session).get(source_id)
    if src is None or not src.gcs_path:
        raise AppError("not_found", 404, "No stored file for this source")
    key = urlparse(src.gcs_path).path.lstrip("/")
    url = await GcsStorage().signed_url(key)
    return SignedUrlOut(
        url=url, mime_type=src.mime_type, is_image=(src.mime_type or "").startswith("image/"),
    )


@router.get("/admin/chapters/{chapter_id}/exercises", response_model=ExercisePage)
async def list_chapter_exercises(
    chapter_id: uuid.UUID, session: SessionDep, status: str | None = "active",
    q: str | None = None, limit: int = 20, offset: int = 0,
) -> ExercisePage:
    rows, total = await LearningRepo(session).exercises_page(
        chapter_id, status=status or None, q=q, limit=limit, offset=offset,
    )
    return ExercisePage(items=[_exercise_admin_out(e) for e in rows], total=total)


@router.get("/admin/chapters/{chapter_id}/material", response_model=ChapterMaterialOut)
async def chapter_material_view(
    chapter_id: uuid.UUID, session: SessionDep, lang: str = "id",
) -> ChapterMaterialOut:
    """What generation will ground on (sources + preview) — surfaces empty-material before generating."""
    ch = await LearningRepo(session).get_chapter(chapter_id)
    if ch is None:
        raise AppError("not_found", 404, "Chapter not found")
    md, per = await chapter_material(ch.chapter_no, lang=lang)
    # show the full merged markdown (admin review); only cap very large chapters to keep the payload
    # sane. 6000 was far too small — a 13-page chapter merges to ~15k chars and looked truncated.
    PREVIEW_CAP = 80_000
    preview = md if len(md) <= PREVIEW_CAP else md[:PREVIEW_CAP] + "\n\n… (dipotong, terlalu panjang)"
    return ChapterMaterialOut(
        chapter_no=ch.chapter_no,
        chunk_count=sum(p["chunk_count"] for p in per),
        sources=[MaterialSource(**p) for p in per],
        markdown_preview=preview,
    )


@router.get("/admin/chapters/{chapter_id}/runs", response_model=list[GenerationRunOut])
async def list_chapter_runs(chapter_id: uuid.UUID, session: SessionDep) -> list[GenerationRunOut]:
    rows = await LearningRepo(session).runs_by_chapter(chapter_id)
    return [
        GenerationRunOut(
            id=r.id, chapter_id=r.chapter_id, status=r.status, params=r.params, model=r.model,
            totals=r.totals, error=r.error, created_at=r.created_at, finished_at=r.finished_at,
        )
        for r in rows
    ]


@router.get("/admin/exercises/{exercise_id}/revisions", response_model=list[RevisionOut])
async def list_exercise_revisions(
    exercise_id: uuid.UUID, session: SessionDep,
) -> list[RevisionOut]:
    return [_revision_out(r) for r in await LearningRepo(session).revisions_by_exercise(exercise_id)]


def _improvement(session) -> ImprovementService:
    return ImprovementService(
        LearningRepo(session), improve_llm=improve_llm_call, commit=session.commit,
        quota=QuotaService(session, get_settings()),
    )


@router.post("/admin/exercises/{exercise_id}/improve", response_model=RevisionOut)
async def improve_exercise(
    exercise_id: uuid.UUID, body: ImproveIn, session: SessionDep, user: CurrentUserDep,
) -> RevisionOut:
    """Ask the LLM to fix one item → stores a PROPOSED revision (approve/reject before it applies)."""
    return await _improvement(session).propose(
        exercise_id, instruction=body.instruction, regenerate=body.regenerate,
        requested_by=user.id,
    )


@router.post("/admin/exercises/revisions/{revision_id}/approve", response_model=RevisionOut)
async def approve_revision(revision_id: uuid.UUID, session: SessionDep) -> RevisionOut:
    """Apply a proposed fix → new version, `edited=true`, prior state snapshotted for revert."""
    return await _improvement(session).approve(revision_id)


@router.post("/admin/exercises/revisions/{revision_id}/reject", response_model=RevisionOut)
async def reject_revision(
    revision_id: uuid.UUID, body: RejectIn, session: SessionDep,
) -> RevisionOut:
    return await _improvement(session).reject(revision_id, note=body.note)


@router.get("/admin/feedback", response_model=FeedbackPage)
async def list_feedback(
    session: SessionDep,
    status: str | None = "pending",
    chapter_id: uuid.UUID | None = None,
    reason: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> FeedbackPage:
    rows, total = await LearningRepo(session).list_feedback(
        status=status or None, chapter_id=chapter_id, reason=reason,
        limit=limit, offset=offset,
    )
    return FeedbackPage(
        items=[_feedback_out(row, ex, ch, user) for row, ex, ch, user in rows],
        total=total,
    )


@router.post("/admin/feedback/{feedback_id}/validate", response_model=FeedbackAdminOut)
async def validate_feedback(
    feedback_id: uuid.UUID, body: ValidateFeedbackIn, session: SessionDep, user: CurrentUserDep,
) -> FeedbackAdminOut:
    repo = LearningRepo(session)
    row = await repo.validate_feedback(
        feedback_id, valid=body.valid, admin_id=user.id, note=body.note,
    )
    if row is None:
        raise AppError("not_found", 404, "Feedback not found")
    ex = await repo.get_exercise(row.exercise_id)
    if ex is None:
        raise AppError("not_found", 404, "Exercise not found")
    ch = await repo.get_chapter(ex.chapter_id)
    from app.models.user import User
    reporter = await session.get(User, row.user_id)
    await session.commit()
    return _feedback_out(row, ex, ch, reporter)


@router.post("/admin/feedback/{feedback_id}/resolve", response_model=FeedbackAdminOut)
async def resolve_feedback_report(
    feedback_id: uuid.UUID, session: SessionDep,
) -> FeedbackAdminOut:
    """Close an open report when the exercise is already fixed (doc 41 §1)."""
    repo = LearningRepo(session)
    row = await repo.get_feedback(feedback_id)
    if row is None:
        raise AppError("not_found", 404, "Feedback not found")
    if row.status not in ("pending", "validated"):
        raise AppError("conflict", 409, f"Feedback is {row.status}, not open")
    row.status = "resolved"
    await session.flush()
    ex = await repo.get_exercise(row.exercise_id)
    if ex is None:
        raise AppError("not_found", 404, "Exercise not found")
    ch = await repo.get_chapter(ex.chapter_id)
    from app.models.user import User
    reporter = await session.get(User, row.user_id)
    await session.commit()
    return _feedback_out(row, ex, ch, reporter)


@router.get("/admin/exercises/{exercise_id}/evidence", response_model=ExerciseEvidenceOut)
async def get_exercise_evidence(exercise_id: uuid.UUID, session: SessionDep) -> ExerciseEvidenceOut:
    ex = await LearningRepo(session).get_exercise(exercise_id)
    if ex is None:
        raise AppError("not_found", 404, "Exercise not found")
    return await evidence_for_exercise(ex)


# ── upload-once + slice-into-chapters (doc 18 §7) ────────────────────────────────────────────

def _staged(session) -> StagedUploadService:
    from datetime import datetime

    from app.models import Source

    storage = GcsStorage()

    async def store_original(data: bytes, file_name: str, mime: str) -> str | None:
        date_prefix = datetime.now().strftime("%Y_%m_%d")
        return await storage.upload(f"originals/{date_prefix}/{file_name}", data, mime)

    async def load_original(src: Source) -> bytes:
        bucket = get_settings().gcs_bucket
        key = (src.gcs_path or "").replace(f"gs://{bucket}/", "")
        return await storage.download(key)

    return StagedUploadService(
        SourceRepo(session), LearningRepo(session),
        prepare=prepare_source, ingest=_schedule_ingest,
        store_original=store_original, load_original=load_original,
        commit=session.commit, translate_title=title_en_from_title_id,
    )


@router.post("/admin/uploads", response_model=StagedUploadOut)
async def stage_upload(
    session: SessionDep, user: CurrentUserDep, file: UploadFile = File(...),
) -> StagedUploadOut:
    """Store a file ONCE; slice it into chapters later via /process (no re-upload per chapter)."""
    data = await file.read()
    return await _staged(session).stage(
        owner_id=user.id, file_name=file.filename or "upload",
        mime=file.content_type or "application/octet-stream", data=data,
    )


@router.get("/admin/uploads", response_model=StagedOriginalPage)
async def list_staged_uploads(
    session: SessionDep, user: CurrentUserDep,
    q: str | None = None, limit: int = 10, offset: int = 0,
) -> StagedOriginalPage:
    """Re-sliceable staged originals + the slices already cut from each (continue without re-upload).

    Paginated + searchable so the "continue slicing" list scales past a handful of files: shows
    which page ranges are already covered and lets the admin resume slicing without re-upload
    (doc 18 §7)."""
    repo = SourceRepo(session)
    rows, total = await repo.list_originals_page(owner_id=user.id, q=q, limit=limit, offset=offset)
    items: list[StagedOriginalOut] = []
    for orig in rows:
        slices = [
            StagedSliceOut(
                source_id=c.id, chapter_no=c.lesson,
                page_start=c.page_start, page_end=c.page_end,
                status=c.status, chunk_count=c.chunk_count,
            )
            for c in await repo.children_of(orig.id)
        ]
        items.append(StagedOriginalOut(
            upload_id=orig.id, file_name=orig.file_name, mime_type=orig.mime_type,
            page_count=orig.page_count, status=orig.status, slices=slices,
        ))
    return StagedOriginalPage(items=items, total=total)


@router.post("/admin/uploads/{upload_id}/process", response_model=ProcessOut)
async def process_upload(
    upload_id: uuid.UUID, body: ProcessIn, session: SessionDep, user: CurrentUserDep,
) -> ProcessOut:
    """Slice the staged file into per-chapter sources + ingest each (or reference-only)."""
    try:
        return await _staged(session).process(upload_id, body, owner_id=user.id)
    except IngestValidationError as e:
        raise AppError("invalid_request", 422, str(e)) from e


@router.post("/admin/sources/{source_id}/payload", response_model=SourcePayloadOut)
async def set_source_payload(
    source_id: uuid.UUID, body: SourcePayloadIn, session: SessionDep,
) -> SourcePayloadOut:
    """Backfill missing metadata (e.g. `lesson`) on a source's chunks + the Postgres row.
    Fixes content ingested before chapters existed so it grounds the right chapter (doc 40)."""
    from app.repositories.vector_repo import VectorRepo

    payload: dict[str, object] = {
        k: v for k, v in {"lesson": body.lesson, "jlpt": body.jlpt}.items() if v is not None
    }
    if not payload:
        raise AppError("invalid_request", 422, "Provide at least one field (lesson / jlpt)")

    vector = VectorRepo()
    try:
        updated = await vector.set_source_payload(str(source_id), payload)
    finally:
        await vector.close()

    # Keep the source row consistent with the chunk backfill (list API reads `sources`).
    src = await SourceRepo(session).get(source_id)
    if src is not None:
        if body.lesson is not None:
            src.lesson = body.lesson
        if body.jlpt is not None:
            src.jlpt = body.jlpt
        await session.commit()
        await emit_source_status(src)

    return SourcePayloadOut(source_id=source_id, updated_points=updated, payload=payload)

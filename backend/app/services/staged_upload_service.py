"""Upload-once + slice-into-chapters (doc 18 §7).

A file is uploaded **once** as a `kind='original'` source stored only in GCS (NEVER raw bytes in
Postgres — see CLAUDE.md "Store the artifact in GCS"). `process` then declares page slices; for
each slice we re-use the existing ingestion (`prepare_source`, which slices the PDF + dedupes) to
create one child `kind='material'` source per chapter (`parent_source_id` → the original),
register the chapter, and kick ingestion. A reference-only upload ingests the whole file with no
chapter. The original stays in GCS so it can be re-sliced later without re-uploading.

`prepare`/`ingest`/`store_original`/`load_original` are injected so the orchestration is
unit-testable without GCS or the parser.
"""
from __future__ import annotations

import hashlib
import uuid
from collections.abc import Awaitable, Callable

from app.core.errors import AppError
from app.jobs.pipeline.pdf import page_count
from app.models import Source
from app.repositories.learning_repo import LearningRepo
from app.repositories.source_repo import SourceRepo
from app.schemas.staged import (
    ProcessIn,
    ProcessOut,
    ProcessResultItem,
    SliceSpec,
    StagedUploadOut,
)

# prepare(file_bytes, original_name, mime, page_start, page_end, lesson, source_lang,
#         translate_to, parent_source_id, jlpt) -> (source_id, should_ingest)
Prepare = Callable[..., Awaitable[tuple[uuid.UUID, bool]]]
Ingest = Callable[[uuid.UUID], None]                       # schedule background ingestion
StoreOriginal = Callable[[bytes, str, str], Awaitable[str | None]]   # -> gs:// path
LoadOriginal = Callable[[Source], Awaitable[bytes]]        # download the staged original
TranslateTitle = Callable[[str], Awaitable[str | None]]    # ID title -> best-effort EN title


class StagedUploadService:
    def __init__(
        self,
        sources: SourceRepo,
        chapters: LearningRepo,
        *,
        prepare: Prepare,
        ingest: Ingest,
        store_original: StoreOriginal,
        load_original: LoadOriginal,
        commit: Callable[[], Awaitable[None]] | None = None,
        translate_title: TranslateTitle | None = None,
    ):
        self.sources = sources
        self.chapters = chapters
        self.prepare = prepare
        self.ingest = ingest
        self.store_original = store_original
        self.load_original = load_original
        self._commit = commit
        self._translate_title = translate_title

    async def _do_commit(self) -> None:
        if self._commit is not None:
            await self._commit()

    async def _title_en_for(self, sl: SliceSpec, *, title_id: str | None = None) -> str | None:
        """EN title: explicit slice override wins; else best-effort LLM from title_id."""
        if sl.title_en:
            return sl.title_en
        tid = (sl.title_id or title_id or "").strip()
        if not tid or self._translate_title is None:
            return None
        try:
            return await self._translate_title(tid)
        except Exception:  # noqa: BLE001 — never block slicing
            return None

    async def _sync_chapter_titles(self, ch, sl: SliceSpec) -> None:
        """Keep chapter row in sync when re-slicing or backfilling missing title_en."""
        if sl.title_id:
            ch.title_id = sl.title_id
        if sl.title_en:
            ch.title_en = sl.title_en
            return
        if ch.title_en:
            return
        tid = (sl.title_id or ch.title_id or "").strip()
        if not tid:
            return
        en = await self._title_en_for(sl, title_id=tid)
        if en:
            ch.title_en = en

    async def stage(
        self, *, owner_id: uuid.UUID, file_name: str, mime: str, data: bytes
    ) -> StagedUploadOut:
        file_hash = hashlib.sha256(data).hexdigest()
        existing = await self.sources.original_by_hash(owner_id, file_hash)
        if existing is not None:   # idempotent re-stage of identical bytes
            return StagedUploadOut(
                upload_id=existing.id, file_name=existing.file_name,
                page_count=existing.page_count, status=existing.status,
            )
        gcs_path = await self.store_original(data, file_name, mime)
        src = await self.sources.add(Source(
            kind="original", file_name=file_name, original_name=file_name, mime_type=mime,
            file_hash=file_hash, page_count=page_count(data), owner_id=owner_id,
            visibility="shared", status="staged", gcs_path=gcs_path,
        ))
        await self._do_commit()
        return StagedUploadOut(
            upload_id=src.id, file_name=src.file_name,
            page_count=src.page_count, status=src.status,
        )

    async def process(
        self, upload_id: uuid.UUID, body: ProcessIn, *, owner_id: uuid.UUID
    ) -> ProcessOut:
        original = await self.sources.get(upload_id)
        if original is None or original.owner_id != owner_id or original.kind != "original":
            raise AppError("not_found", 404, "Staged upload not found")

        # fetch the original bytes once (from GCS) and slice from them per chapter
        data = await self.load_original(original)
        items: list[ProcessResultItem] = []

        if body.reference or not body.slices:
            sid, should = await self.prepare(
                file_bytes=data, original_name=original.file_name, mime=original.mime_type,
                page_start=None, page_end=None, lesson=None,
                source_lang=body.source_lang, translate_to=body.translate_to,
                parent_source_id=original.id, jlpt=body.level,
            )
            if should:
                self.ingest(sid)
            items.append(ProcessResultItem(
                source_id=sid, chapter_id=None, chapter_no=None,
                status="ingesting" if should else "duplicate",
            ))
        else:
            for sl in body.slices:
                sid, should = await self.prepare(
                    file_bytes=data, original_name=original.file_name, mime=original.mime_type,
                    page_start=sl.page_from, page_end=sl.page_to, lesson=sl.chapter_no,
                    source_lang=body.source_lang, translate_to=body.translate_to,
                    parent_source_id=original.id, jlpt=body.level,
                )
                ch = await self.chapters.chapter_by_level_no(body.level, sl.chapter_no)
                if ch is None:
                    title_en = await self._title_en_for(sl)
                    ch = await self.chapters.create_chapter(
                        level=body.level, chapter_no=sl.chapter_no, title_id=sl.title_id,
                        title_en=title_en, order_index=sl.chapter_no,
                    )
                else:
                    await self._sync_chapter_titles(ch, sl)
                if should:
                    self.ingest(sid)
                items.append(ProcessResultItem(
                    source_id=sid, chapter_id=ch.id, chapter_no=sl.chapter_no,
                    status="ingesting" if should else "duplicate",
                ))

        original.status = "done"
        await self._do_commit()
        return ProcessOut(upload_id=original.id, items=items)

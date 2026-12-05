"""Postgres data access for sources + the dev parser cache."""
import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import RawParse, Source


class SourceRepo:
    def __init__(self, session: AsyncSession):
        self.s = session

    async def add(self, src: Source) -> Source:
        self.s.add(src)
        await self.s.flush()
        return src

    async def get(self, source_id: uuid.UUID) -> Source | None:
        return await self.s.get(Source, source_id)

    async def by_lesson(self, lesson: int) -> list[Source]:
        """Sources tagged with this Bab/lesson (Postgres) — the chapter's material (doc 40)."""
        q = select(Source).where(Source.lesson == lesson).order_by(Source.created_at)
        return list((await self.s.scalars(q)).all())

    async def list_recent(self, limit: int = 50) -> list[Source]:
        return list(await self.s.scalars(select(Source).order_by(Source.created_at.desc()).limit(limit)))

    async def original_by_hash(self, owner_id: uuid.UUID, file_hash: str) -> Source | None:
        """An already-staged `kind='original'` parent for these bytes (idempotent re-stage)."""
        return await self.s.scalar(
            select(Source).where(
                Source.owner_id == owner_id,
                Source.file_hash == file_hash,
                Source.kind == "original",
            )
        )

    async def list_originals(self, owner_id: uuid.UUID) -> list[Source]:
        """Staged `kind='original'` parents (newest first) — the re-sliceable uploads (doc 18 §7)."""
        q = (
            select(Source)
            .where(Source.owner_id == owner_id, Source.kind == "original")
            .order_by(Source.created_at.desc())
        )
        return list((await self.s.scalars(q)).all())

    async def list_originals_page(
        self, *, owner_id: uuid.UUID | None = None, q: str | None = None,
        limit: int = 10, offset: int = 0,
    ) -> tuple[list[Source], int]:
        """Paginated + searchable staged `kind='original'` parents (newest first).

        Scales the "continue slicing" list past a handful of cards (doc 18 §7). Search matches
        file_name/original_name (ilike). Owner-scoped when `owner_id` is given.
        """
        base = select(Source).where(Source.kind == "original")
        if owner_id is not None:
            base = base.where(Source.owner_id == owner_id)
        if q:
            like = f"%{q}%"
            base = base.where(or_(Source.file_name.ilike(like), Source.original_name.ilike(like)))
        total = await self.s.scalar(select(func.count()).select_from(base.subquery())) or 0
        rows = list(
            (await self.s.scalars(
                base.order_by(Source.created_at.desc()).limit(limit).offset(offset)
            )).all()
        )
        return rows, int(total)

    async def children_of(self, parent_id: uuid.UUID) -> list[Source]:
        """The slices already cut from an original, ordered by page — shows what's covered."""
        q = (
            select(Source)
            .where(Source.parent_source_id == parent_id)
            .order_by(Source.page_start, Source.created_at)
        )
        return list((await self.s.scalars(q)).all())

    async def list_page(
        self, *, q: str | None = None, limit: int = 20, offset: int = 0,
        file_type: str | None = None,
    ) -> tuple[list[Source], int]:
        """Paginated + searchable content sources for the admin DataTable.

        Excludes `kind='original'` staged parents — they hold no chunks (they only exist to be
        re-sliced); the table shows the ingestible material/slice sources. `file_type` narrows by
        MIME family: "pdf" → PDFs, "image" → images, None/"all" → no MIME filter.
        """
        base = select(Source).where(Source.kind != "original")
        if file_type == "pdf":
            base = base.where(Source.mime_type.ilike("application/pdf"))
        elif file_type == "image":
            base = base.where(Source.mime_type.ilike("image/%"))
        if q:
            like = f"%{q}%"
            base = base.where(or_(Source.file_name.ilike(like), Source.original_name.ilike(like)))
        total = await self.s.scalar(select(func.count()).select_from(base.subquery())) or 0
        rows = list(
            (await self.s.scalars(
                base.order_by(Source.created_at.desc()).limit(limit).offset(offset)
            )).all()
        )
        return rows, int(total)

    async def material_source_counts(self) -> dict[int, int]:
        """Count of material sources per lesson (chapter_no) — which chapters have grounding.

        Surfaces in the admin chapters table so it's clear which chapters can generate non-null
        content (a chapter's `lesson` == its `chapter_no` by convention; doc 40).
        """
        rows = await self.s.execute(
            select(Source.lesson, func.count())
            .where(Source.kind == "material", Source.lesson.is_not(None))
            .group_by(Source.lesson)
        )
        return {int(lesson): int(n) for lesson, n in rows.all()}

    async def raw_by_file_hash(self, file_hash: str | None, params_hash: str) -> RawParse | None:
        """Content-addressed cache lookup: same bytes + same parse params -> reuse the parse."""
        if not file_hash:
            return None
        return await self.s.scalar(select(RawParse).where(
            RawParse.file_hash == file_hash, RawParse.params_hash == params_hash))

    async def find_ready_duplicate(
        self, file_hash: str | None, source_lang: str, translate_to: list[str], lesson: int | None
    ) -> Source | None:
        """An already-`ready` source with identical content + ingest params (full idempotency).

        Re-uploading the exact same file with the same lang/lesson/translations is a no-op: we
        reuse it and skip parse + embed + multimodal entirely. Different params still re-process.
        """
        if not file_hash:
            return None
        stmt = select(Source).where(
            Source.file_hash == file_hash, Source.status == "ready",
            Source.source_lang == source_lang)
        stmt = stmt.where(Source.lesson == lesson) if lesson is not None else stmt.where(
            Source.lesson.is_(None))
        for cand in await self.s.scalars(stmt.order_by(Source.created_at.desc())):
            if list(cand.translate_to or []) == list(translate_to or []):
                return cand
        return None

    async def add_raw(self, raw: RawParse) -> RawParse:
        self.s.add(raw)
        await self.s.flush()
        return raw

"""Vector store access — the pgvector `chunks` table (ADR-018, doc 09). Upsert + filtered search +
ordered scroll are defined against **our** ChunkPayload schema (`schemas/vector.py`), not any
parser's shape (ADR-013).

`VectorRepo()` owns one lazily opened session: reads share it, every write commits immediately.
Always `await close()`.
"""
import uuid

from sqlalchemy import ColumnElement, bindparam, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import new_session
from app.models import Chunk
from app.schemas.vector import ChunkPayload

_UPSERT_BATCH = 500  # rows per INSERT; keeps bind params well under Postgres' 32767 limit


def _tenant(owner_id: str) -> ColumnElement[bool]:
    """ADR-009: shared material or the caller's own private material. Never optional."""
    return or_(Chunk.visibility == "shared", Chunk.owner_id == owner_id)


class VectorRepo:
    def __init__(self) -> None:
        self._session: AsyncSession | None = None

    def _s(self) -> AsyncSession:
        if self._session is None:
            self._session = new_session()
        return self._session

    async def upsert(self, points: list[tuple[str, list[float], ChunkPayload]]) -> None:
        s = self._s()
        for i in range(0, len(points), _UPSERT_BATCH):
            stmt = insert(Chunk).values([
                {"id": uuid.UUID(pid), "source_id": uuid.UUID(pl.source_id),
                 "embedding": vec, "payload": pl.model_dump()}
                for pid, vec, pl in points[i:i + _UPSERT_BATCH]
            ])
            # ids are global + content-stable: last writer owns the row (as Qdrant upserts did)
            await s.execute(stmt.on_conflict_do_update(index_elements=[Chunk.id], set_={
                "source_id": stmt.excluded.source_id,
                "embedding": stmt.excluded.embedding,
                "payload": stmt.excluded.payload,
            }))
        await s.commit()

    async def delete_source(self, source_id: str) -> None:
        s = self._s()
        await s.execute(delete(Chunk).where(Chunk.source_id == uuid.UUID(source_id)))
        await s.commit()

    async def search(self, vector: list[float], *, owner_id: str, top_k: int = 8,
                     lesson: int | None = None, lang: str | None = None) -> list[dict]:
        dist = Chunk.embedding.cosine_distance(vector)
        q = select(Chunk.id, Chunk.payload, (1 - dist).label("score")).where(_tenant(owner_id))
        if lesson:  # 0 / None == no lesson filter
            q = q.where(Chunk.lesson == lesson)
        if lang:  # filter to the UI language (id / en); None == any language
            q = q.where(Chunk.lang == lang)
        rows = (await self._s().execute(q.order_by(dist).limit(top_k))).all()
        return [{"id": str(r.id), "score": float(r.score), "payload": r.payload} for r in rows]

    async def scroll_chunks(
        self,
        *,
        owner_id: str,
        source_id: str | None = None,
        lesson: int | None = None,
        lang: str | None = None,
        page_from: int | None = None,
        page_to: int | None = None,
    ) -> list[dict]:
        """Read back ALL chunks matching the filter (no vector) in document order, so callers can
        merge them into a full page/chapter markdown (ADR-014, doc 40). Tenant isolation is
        mandatory (ADR-009): only `shared` or the caller's own private chunks."""
        q = select(Chunk.id, Chunk.payload).where(_tenant(owner_id))
        if source_id:
            q = q.where(Chunk.source_id == uuid.UUID(source_id))
        if lesson is not None:
            q = q.where(Chunk.lesson == lesson)
        if lang:
            q = q.where(Chunk.lang == lang)
        if page_from is not None:
            q = q.where(Chunk.page >= page_from)
        if page_to is not None:
            q = q.where(Chunk.page <= page_to)
        q = q.order_by(Chunk.source_id, Chunk.lang, Chunk.page, Chunk.chunk_index)
        return [{"id": str(r.id), "payload": r.payload} for r in (await self._s().execute(q)).all()]

    async def set_source_payload(self, source_id: str, payload: dict) -> int:
        """Merge fields (e.g. `lesson`, `jlpt`) into the payload of ALL chunks of a source —
        backfill metadata missing at ingest. Generated filter columns follow. Returns rows patched."""
        s = self._s()
        res = await s.execute(
            update(Chunk)
            .where(Chunk.source_id == uuid.UUID(source_id))
            .values(payload=Chunk.payload.op("||")(bindparam("patch", payload, type_=JSONB)))
        )
        await s.commit()
        return int(res.rowcount or 0)  # type: ignore[attr-defined]

    async def count(self) -> int:
        return int(await self._s().scalar(select(func.count()).select_from(Chunk)) or 0)

    async def retrieve_by_ids(self, ids: list[str]) -> list[dict]:
        """Point lookups by chunk id — admin evidence review (doc 41). Malformed ids are skipped."""
        uuids: list[uuid.UUID] = []
        for i in ids:
            try:
                uuids.append(uuid.UUID(str(i)))
            except ValueError:
                continue
        if not uuids:
            return []
        q = select(Chunk.id, Chunk.payload).where(Chunk.id.in_(uuids))
        return [{"id": str(r.id), "payload": r.payload} for r in (await self._s().execute(q)).all()]

    async def close(self) -> None:
        if self._session is not None:
            await self._session.close()
            self._session = None

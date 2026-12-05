"""VectorRepo on pgvector (ADR-018, doc 09): mandatory tenant filter (ADR-009), search/scroll
filters, upsert/patch/delete semantics, FK cascade.

Opt-in — needs a Postgres where the pgvector extension is available:
    TEST_DATABASE_URL=postgresql+asyncpg://fjung@localhost:5432/nihonjung \
        uv run pytest tests/services/test_vector_repo_pg.py
Tables are created in a throwaway schema and dropped afterwards, so real data is never touched.
Deliberately NOT keyed off DATABASE_URL (backend/.env points at prod).
"""
import os
import uuid

import pytest
from sqlalchemy import delete, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.db.session as db_session
from app.db.base import Base
from app.models import Chunk, RawParse, Source
from app.repositories.vector_repo import VectorRepo
from app.schemas.vector import ChunkPayload

URL = os.getenv("TEST_DATABASE_URL", "")
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not URL, reason="set TEST_DATABASE_URL (a Postgres with pgvector)"),
]

ME, OTHER = "owner-me", "owner-other"
DIM = 1536


def vec(*hot: int) -> list[float]:
    v = [0.0] * DIM
    for i in hot:
        v[i] = 1.0
    return v


def point(source_id: uuid.UUID, v: list[float], *, owner: str = ME, visibility: str = "shared",
          lesson: int | None = None, lang: str = "id", page: int | None = None, idx: int = 0,
          text_: str = "t", pid: str | None = None) -> tuple[str, list[float], ChunkPayload]:
    return pid or str(uuid.uuid4()), v, ChunkPayload(
        source_id=str(source_id), owner_id=owner, visibility=visibility, file_name="t.pdf",
        lesson=lesson, lang=lang, page=page, chunk_index=idx, text=text_,
    )


@pytest.fixture
async def env(monkeypatch):
    schema = f"vectest_{uuid.uuid4().hex[:8]}"
    engine = create_async_engine(URL, connect_args={
        "statement_cache_size": 0, "server_settings": {"search_path": f"{schema},public"},
    })
    tables = [RawParse.__table__, Source.__table__, Chunk.__table__]
    async with engine.begin() as c:
        await c.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await c.execute(text(f"CREATE SCHEMA {schema}"))
        # checkfirst=False: the real public.* tables are visible on the search_path, and the
        # default check would skip creating these and let the tests write into real data.
        await c.run_sync(lambda sc: Base.metadata.create_all(sc, tables=tables, checkfirst=False))
        for t in tables:  # hard guard: every name the repo uses must resolve to the throwaway schema
            resolved = await c.scalar(text(
                "SELECT n.nspname FROM pg_class r JOIN pg_namespace n ON n.oid = r.relnamespace"
                " WHERE r.oid = to_regclass(:t)"), {"t": t.name})
            assert resolved == schema, f"{t.name} resolves to {resolved!r}, not {schema!r}"
    maker = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    monkeypatch.setattr(db_session, "_sessionmaker", maker)

    async def add_source() -> uuid.UUID:
        sid = uuid.uuid4()
        async with maker() as s:
            s.add(Source(id=sid, file_name="t.pdf", original_name="t.pdf",
                         mime_type="application/pdf", owner_id=uuid.uuid4()))
            await s.commit()
        return sid

    repo = VectorRepo()
    try:
        yield repo, add_source, maker
    finally:
        await repo.close()
        async with engine.begin() as c:
            await c.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        await engine.dispose()


async def test_search_ranks_by_cosine_and_always_applies_tenant_filter(env):
    """ADR-009: shared + my private chunks are visible; another owner's private chunk never is."""
    repo, add_source, _ = env
    sid = await add_source()
    shared, mine, theirs, far = (
        point(sid, vec(0)),
        point(sid, vec(0, 1), visibility="private"),
        point(sid, vec(0), owner=OTHER, visibility="private"),  # identical vector to `shared`
        point(sid, vec(5)),
    )
    await repo.upsert([shared, mine, theirs, far])

    hits = await repo.search(vec(0), owner_id=ME, top_k=10)
    ids = [h["id"] for h in hits]
    assert ids[0] == shared[0] and hits[0]["score"] == pytest.approx(1.0)
    assert set(ids) == {shared[0], mine[0], far[0]}  # never `theirs`

    other_ids = {h["id"] for h in await repo.search(vec(0), owner_id=OTHER, top_k=10)}
    assert theirs[0] in other_ids and mine[0] not in other_ids


async def test_search_lesson_and_lang_filters(env):
    repo, add_source, _ = env
    sid = await add_source()
    l1_id, l2_id, l2_en = (point(sid, vec(0), lesson=1), point(sid, vec(0), lesson=2),
                           point(sid, vec(0), lesson=2, lang="en"))
    await repo.upsert([l1_id, l2_id, l2_en])

    assert [h["id"] for h in await repo.search(vec(0), owner_id=ME, lesson=2, lang="en")] == [l2_en[0]]
    assert len(await repo.search(vec(0), owner_id=ME, lesson=0)) == 3  # 0 == no lesson filter


async def test_scroll_page_range_in_document_order_with_tenant_filter(env):
    repo, add_source, _ = env
    sid = await add_source()
    await repo.upsert([
        point(sid, vec(0), page=3, idx=4), point(sid, vec(0), page=1, idx=0),
        point(sid, vec(0), page=2, idx=2), point(sid, vec(0), page=2, idx=1),
        point(sid, vec(0), page=2, idx=3, owner=OTHER, visibility="private"),
    ])
    rows = await repo.scroll_chunks(owner_id=ME, source_id=str(sid), page_from=2, page_to=3)
    assert [(r["payload"]["page"], r["payload"]["chunk_index"]) for r in rows] == [(2, 1), (2, 2), (3, 4)]


async def test_upsert_is_idempotent_and_last_writer_owns_shared_ids(env):
    """Same content-stable id twice → one row; a later source re-owns it (as Qdrant upserts did)."""
    repo, add_source, _ = env
    a, b = await add_source(), await add_source()
    pid = str(uuid.uuid4())
    await repo.upsert([point(a, vec(0), pid=pid, text_="first")])
    await repo.upsert([point(b, vec(1), pid=pid, text_="second")])

    assert await repo.count() == 1
    [row] = await repo.retrieve_by_ids([pid])
    assert row["payload"]["text"] == "second" and row["payload"]["source_id"] == str(b)


async def test_set_source_payload_patches_payload_and_generated_filter_columns(env):
    repo, add_source, _ = env
    sid = await add_source()
    await repo.upsert([point(sid, vec(0)), point(sid, vec(1))])

    assert await repo.set_source_payload(str(sid), {"lesson": 7, "jlpt": "N5"}) == 2
    rows = await repo.scroll_chunks(owner_id=ME, lesson=7)  # generated `lesson` column followed
    assert len(rows) == 2 and all(r["payload"]["jlpt"] == "N5" for r in rows)


async def test_delete_source_and_fk_cascade(env):
    repo, add_source, maker = env
    a, b = await add_source(), await add_source()
    await repo.upsert([point(a, vec(0)), point(b, vec(1))])

    await repo.delete_source(str(a))
    assert await repo.scroll_chunks(owner_id=ME, source_id=str(a)) == []

    async with maker() as s:  # deleting the source row drops its vectors (ON DELETE CASCADE)
        await s.execute(delete(Source).where(Source.id == b))
        await s.commit()
    assert await repo.count() == 0


async def test_retrieve_by_ids_skips_malformed_ids(env):
    repo, add_source, _ = env
    sid = await add_source()
    p = point(sid, vec(0))
    await repo.upsert([p])
    assert [r["id"] for r in await repo.retrieve_by_ids(["page-3", p[0], "nope"])] == [p[0]]
    assert await repo.retrieve_by_ids(["page-3"]) == []

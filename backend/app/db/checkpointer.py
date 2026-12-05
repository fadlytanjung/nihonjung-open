"""Durable LangGraph checkpointer — Postgres-backed conversation persistence (doc 34).

The voice translator's running transcript is a LangGraph thread (`thread_id = session_id`). We
persist it with `AsyncPostgresSaver` over a psycopg3 connection **pool** so threads survive
restarts and can be resumed — not the in-process `MemorySaver`.

psycopg3 is used here (not asyncpg/SQLAlchemy) because that's what `AsyncPostgresSaver` speaks;
it shares the same database, on its own pool. `prepare_threshold=0` keeps it PgBouncer-safe
(transaction-mode pooler can't reuse server-side prepared statements — same reason the asyncpg
engine sets `statement_cache_size=0`, CLAUDE.md).
"""
from __future__ import annotations

import logging

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg_pool import AsyncConnectionPool

from app.core.config import get_settings

log = logging.getLogger(__name__)

_checkpointer: AsyncPostgresSaver | None = None
_pool: AsyncConnectionPool | None = None


def _strip_driver(url: str) -> str:
    """Convert a SQLAlchemy/asyncpg URL to a plain psycopg conninfo."""
    for prefix in (
        "postgresql+asyncpg://",
        "postgresql+psycopg2://",
        "postgresql+psycopg://",
        "postgres://",
    ):
        if url.startswith(prefix):
            return "postgresql://" + url[len(prefix) :]
    return url  # already a plain postgresql:// conninfo


def _psycopg_conninfo(url: str) -> str:
    """Back-compat shim (diagnostics) — just strips the driver prefix."""
    return _strip_driver(url)


def _checkpointer_conninfo() -> str:
    """Session-mode psycopg conninfo for the checkpointer.

    The app's asyncpg engine uses Supabase's TRANSACTION pooler (:6543), which can't run the
    checkpointer's prepared statements / pipeline. Prefer an explicit `checkpointer_database_url`;
    otherwise derive a session-mode URL by switching the Supabase pooler port :6543 → :5432.
    """
    s = get_settings()
    if s.checkpointer_database_url:
        return _strip_driver(s.checkpointer_database_url)
    url = _strip_driver(s.database_url)
    return url.replace(":6543/", ":5432/").replace(":6543?", ":5432?")


async def init_checkpointer() -> AsyncPostgresSaver:
    """Open the pool + create checkpoint tables (idempotent). Called once at startup."""
    global _checkpointer, _pool
    if _checkpointer is not None:
        return _checkpointer

    conninfo = _checkpointer_conninfo()
    _pool = AsyncConnectionPool(
        conninfo=conninfo,
        min_size=1,
        max_size=4,  # personal-scale; keep modest to respect Supabase session-pooler limits
        max_idle=120,
        max_lifetime=1800,
        timeout=30,
        check=AsyncConnectionPool.check_connection,
        # autocommit + prepare_threshold=0 is the langgraph-recommended setup. It needs a
        # SESSION-mode connection (see _checkpointer_conninfo) — prepared statements + pipeline.
        kwargs={"autocommit": True, "prepare_threshold": 0},
        open=False,
    )
    await _pool.open()
    await _pool.check()

    _checkpointer = AsyncPostgresSaver(conn=_pool)  # type: ignore[arg-type]
    await _checkpointer.setup()  # creates checkpoint tables if absent (idempotent)
    log.info("LangGraph Postgres checkpointer initialised (pool min=1 max=5)")
    return _checkpointer


async def get_checkpointer() -> AsyncPostgresSaver:
    """Return the checkpointer, lazily initialising it if startup didn't run (e.g. tests)."""
    if _checkpointer is None:
        await init_checkpointer()
    assert _checkpointer is not None
    return _checkpointer


async def close_checkpointer() -> None:
    """Close the pool at shutdown."""
    global _checkpointer, _pool
    if _pool is not None:
        await _pool.close()
        log.info("Checkpointer connection pool closed")
    _checkpointer = None
    _pool = None

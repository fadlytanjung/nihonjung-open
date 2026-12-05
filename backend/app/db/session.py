from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings

_engine = None
_sessionmaker: async_sessionmaker[AsyncSession] | None = None


def _asyncpg_url(url: str) -> str:
    """Force the async driver. The app uses asyncpg; Alembic swaps to psycopg2 separately, and the
    secret's DATABASE_URL may be bare `postgresql://` or `+psycopg2` — both break create_async_engine.
    """
    for prefix in ("postgresql+psycopg2://", "postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+asyncpg://" + url[len(prefix):]
    return url  # already +asyncpg (or some other backend)


def init_engine() -> None:
    global _engine, _sessionmaker
    if _engine is not None:
        return
    settings = get_settings()
    _engine = create_async_engine(
        _asyncpg_url(settings.database_url),
        pool_pre_ping=True,
        future=True,
        # PgBouncer transaction-mode pooler can't reuse asyncpg's prepared statements (CLAUDE.md).
        connect_args={"statement_cache_size": 0},
    )
    _sessionmaker = async_sessionmaker(_engine, expire_on_commit=False, autoflush=False)


async def dispose_engine() -> None:
    global _engine, _sessionmaker
    if _engine is not None:
        await _engine.dispose()
    _engine, _sessionmaker = None, None


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency."""
    assert _sessionmaker is not None, "engine not initialised"
    async with _sessionmaker() as session:
        yield session


def new_session() -> AsyncSession:
    """A session the caller owns and must close — for long-lived repos (VectorRepo, doc 09 §3)."""
    assert _sessionmaker is not None, "engine not initialised"
    return _sessionmaker()


@asynccontextmanager
async def session_scope() -> AsyncIterator[AsyncSession]:
    """Standalone session for background tasks / scripts."""
    assert _sessionmaker is not None, "engine not initialised"
    async with _sessionmaker() as session:
        yield session

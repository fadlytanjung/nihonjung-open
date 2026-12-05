# backend/08 — Repositories (Data Access Layer)

> The only layer that talks to Postgres. Repositories own SQL/ORM queries; services own
> transactions + business logic. This keeps queries testable and centralizes the
> **ownership/visibility filters** that enforce tenant isolation
> ([`12-security-and-quota.md`](12-security-and-quota.md)). Vector access (pgvector `chunks`) lives in its own
> repo ([`09-vector-store-pgvector.md`](09-vector-store-pgvector.md)).

---

## 1. Session & engine

```python
# app/db/session.py
from collections.abc import AsyncIterator
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from app.core.config import Settings

def make_engine(settings: Settings):
    return create_async_engine(
        settings.database_url,                     # transaction-mode POOLER url
        pool_size=settings.database_pool_size,
        max_overflow=settings.database_max_overflow,
        pool_pre_ping=True,
        # PgBouncer transaction mode → disable client-side prepared-stmt cache
        connect_args={"statement_cache_size": 0},
    )

_sessionmaker: async_sessionmaker[AsyncSession] | None = None

def init_sessionmaker(engine) -> None:
    global _sessionmaker
    _sessionmaker = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)

async def get_session() -> AsyncIterator[AsyncSession]:
    assert _sessionmaker is not None
    async with _sessionmaker() as session:
        yield session                              # caller (service) commits; on error, rollback
```

> **PgBouncer note:** transaction-mode pooling forbids server-side prepared statements;
> `statement_cache_size=0` (and asyncpg's prepared-statement handling) must be set or you'll
> hit `DuplicatePreparedStatementError` under load. Documented in
> [`26-environment-and-config.md`](26-environment-and-config.md).

---

## 2. Repository pattern

```python
# app/repositories/base.py
from sqlalchemy.ext.asyncio import AsyncSession

class Repository:
    def __init__(self, session: AsyncSession):
        self.s = session
    # repositories DO NOT commit — the service owns the transaction boundary
```

- A repo takes a session, runs queries, **does not commit**. The service method opens the
  unit of work and commits once. This makes multi-repo transactions trivial and tests fast.
- Repos return ORM models or row tuples; services convert to DTOs.

---

## 3. User / quota / usage

```python
# app/repositories/user_repo.py
import uuid
from datetime import date
from sqlalchemy import select, text
from app.repositories.base import Repository
from app.models.user import User, Quota, UsageDaily

class UserRepo(Repository):
    async def by_email(self, email: str) -> User | None:
        return await self.s.scalar(select(User).where(User.email == email))

    async def by_id(self, uid: uuid.UUID) -> User | None:
        return await self.s.get(User, uid)

    async def upsert_from_oauth(self, *, email: str, google_sub: str,
                                display_name: str | None, role: str) -> User:
        user = await self.by_email(email)
        if user is None:
            user = User(email=email, google_sub=google_sub, display_name=display_name, role=role)
            user.quota = Quota()                   # defaults from model
            self.s.add(user)
        else:
            user.google_sub = google_sub
            user.last_login_at = text("now()")
        return user


class UsageRepo(Repository):
    async def get_today(self, uid: uuid.UUID) -> UsageDaily | None:
        return await self.s.get(UsageDaily, {"user_id": uid, "day": date.today()})

    async def add_audio_seconds(self, uid: uuid.UUID, delta: int) -> int:
        """Atomic increment; creates today's row on first use. Returns new total."""
        row = await self.s.execute(text("""
            INSERT INTO usage_daily (user_id, day, audio_seconds_used)
            VALUES (:uid, current_date, :delta)
            ON CONFLICT (user_id, day) DO UPDATE
              SET audio_seconds_used = usage_daily.audio_seconds_used + EXCLUDED.audio_seconds_used,
                  updated_at = now()
            RETURNING audio_seconds_used
        """), {"uid": uid, "delta": delta})
        return row.scalar_one()

    async def add_tokens(self, uid: uuid.UUID, *, tin: int, tout: int, cost: float) -> None:
        await self.s.execute(text("""
            INSERT INTO usage_daily (user_id, day, input_tokens_used, output_tokens_used, est_cost_usd)
            VALUES (:uid, current_date, :tin, :tout, :cost)
            ON CONFLICT (user_id, day) DO UPDATE
              SET input_tokens_used  = usage_daily.input_tokens_used  + EXCLUDED.input_tokens_used,
                  output_tokens_used = usage_daily.output_tokens_used + EXCLUDED.output_tokens_used,
                  est_cost_usd       = usage_daily.est_cost_usd       + EXCLUDED.est_cost_usd,
                  updated_at = now()
        """), {"uid": uid, "tin": tin, "tout": tout, "cost": cost})
```

The atomic upserts are the backbone of quota metering across Cloud Run instances (no row
lock needed; the `ON CONFLICT … += EXCLUDED` is concurrency-safe).

---

## 4. SRS repo (the due-queue + idempotent sync)

```python
# app/repositories/srs_repo.py
import uuid
from datetime import datetime
from sqlalchemy import select, func
from app.repositories.base import Repository
from app.models.srs import Card, ReviewLog

class SrsRepo(Repository):
    async def due_cards(self, uid: uuid.UUID, *, limit: int = 50,
                        deck_id: uuid.UUID | None = None) -> list[Card]:
        q = (select(Card)
             .where(Card.user_id == uid, ~Card.suspended, Card.due <= func.now())
             .order_by(Card.due)
             .limit(limit))                        # uses ix_cards_user_due partial index
        if deck_id:
            q = q.where(Card.deck_id == deck_id)
        return list(await self.s.scalars(q))

    async def review_already_applied(self, client_id: str) -> ReviewLog | None:
        # idempotency for offline sync — uq_review_logs_client
        return await self.s.scalar(select(ReviewLog).where(ReviewLog.client_id == client_id))

    async def get_card(self, uid: uuid.UUID, card_id: uuid.UUID) -> Card | None:
        card = await self.s.get(Card, card_id)
        return card if card and card.user_id == uid else None   # ownership check
```

The actual FSRS recompute + write is orchestrated by the SRS service
([`24-srs-fsrs-service.md`](24-srs-fsrs-service.md)); the repo only reads/writes rows.

---

## 5. Content & source repos (ownership/visibility baked in)

```python
# app/repositories/source_repo.py
import uuid
from sqlalchemy import select, or_
from app.repositories.base import Repository
from app.models.source import Source
from app.models.enums import Visibility

class SourceRepo(Repository):
    def _visible(self, uid: uuid.UUID):
        # the canonical tenant filter — reused everywhere shared content is read
        return or_(Source.visibility == Visibility.shared, Source.owner_id == uid)

    async def list_for(self, uid: uuid.UUID, *, limit: int, cursor: str | None):
        q = select(Source).where(self._visible(uid)).order_by(Source.created_at.desc()).limit(limit + 1)
        # ... cursor decode/encode omitted ...
        return list(await self.s.scalars(q))

    async def by_hash(self, owner_id: uuid.UUID, file_hash: str) -> Source | None:
        return await self.s.scalar(
            select(Source).where(Source.owner_id == owner_id, Source.file_hash == file_hash))
```

> **Isolation rule (ADR-009):** every read of shared content goes through a `_visible(uid)`
> filter. The same predicate is `_tenant()` in `vector_repo`
> ([`09`](09-vector-store-pgvector.md)). Reviewers/tests assert it's present on every
> content query.

---

## 6. Transaction boundaries (service example)

```python
# in a service: one unit of work spanning repos
async def grade_and_maybe_mint(self, session, uid, item_id, answer):
    grammar = GrammarRepo(session); srs = SrsRepo(session)
    result = await self.llm.grade(...)            # external, no DB lock held
    if result.wrong and result.mint:
        srs.s.add(make_card(...))
    await session.commit()                        # single commit
    return result
```

Keep external (LLM/GCS) calls **outside** the open transaction where possible to avoid
holding DB connections during slow network I/O.

## 7. Open questions / to verify
- Cursor pagination encoding (opaque base64 of `(created_at,id)`) — finalize helper.
- Whether to add a thin `unit_of_work` context manager wrapping sessionmaker + commit/rollback
  to standardize service transactions.

> Next: [`09-vector-store-pgvector.md`](09-vector-store-pgvector.md).

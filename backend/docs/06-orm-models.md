# backend/06 — ORM Models (SQLAlchemy 2.0)

> The async SQLAlchemy 2.0 models that map 1:1 to the DDL in
> [`05-database-schema.md`](05-database-schema.md). Typed with `Mapped[...]`, UUIDv7 PKs
> (ADR-006), `snake_case` columns, enums shared with the DB enum types. Repositories
> ([`08-repositories.md`](08-repositories.md)) consume these; Pydantic DTOs
> ([`07-pydantic-schemas.md`](07-pydantic-schemas.md)) are separate (never expose ORM rows
> directly over the wire).

---

## 1. Base, mixins, conventions

```python
# app/db/base.py
import uuid
from datetime import datetime
from sqlalchemy import MetaData, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s",
    "pk": "pk_%(table_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)


def uuid7() -> uuid.UUID:
    # app-side UUIDv7 (time-sortable). Use the `uuid_utils` lib; shim shown for clarity.
    import uuid_utils
    return uuid.UUID(bytes=uuid_utils.uuid7().bytes)


class PKMixin:
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())
```

- **`onupdate=func.now()`** complements the DB trigger so the value is correct whether the
  write goes through the ORM or raw SQL.
- **Enums:** Python `enum.StrEnum` aligned to the Postgres `CREATE TYPE` names; bound with
  `Enum(..., name="<pg_type>", create_type=False)` so Alembic doesn't recreate them.

```python
# app/models/enums.py
from enum import StrEnum

class UserRole(StrEnum):      admin = "admin"; learner = "learner"
class UiLang(StrEnum):        id = "id"; en = "en"
class SourceStatus(StrEnum):  staged="staged"; pending="pending"; parsing="parsing"; ready="ready"; failed="failed"; done="done"; superseded="superseded"  # staged/done apply to kind='original'
class Visibility(StrEnum):    shared="shared"; private="private"
class CardType(StrEnum):      kanji="kanji"; vocab="vocab"; grammar="grammar"; production="production"
class ReviewMode(StrEnum):    recognition="recognition"; production="production"; spoken="spoken"
class SessionMode(StrEnum):   conversation="conversation"; spoken_reading="spoken_reading"; translator="translator"
class DrillType(StrEnum):     fill_particle="fill_particle"; transform="transform"; mcq="mcq"; free_text="free_text"
```

---

## 2. Identity, access & quota

```python
# app/models/user.py
import uuid
from datetime import datetime
from sqlalchemy import Enum, String, Boolean, ForeignKey
from sqlalchemy.dialects.postgresql import CITEXT
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base, PKMixin, TimestampMixin
from app.models.enums import UserRole, UiLang


class User(Base, PKMixin, TimestampMixin):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(CITEXT, unique=True)
    display_name: Mapped[str | None]
    role: Mapped[UserRole] = mapped_column(Enum(UserRole, name="user_role", create_type=False),
                                           default=UserRole.learner)
    ui_lang: Mapped[UiLang] = mapped_column(Enum(UiLang, name="ui_lang", create_type=False),
                                            default=UiLang.id)
    google_sub: Mapped[str | None] = mapped_column(unique=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_login_at: Mapped[datetime | None]

    quota: Mapped["Quota"] = relationship(back_populates="user", uselist=False,
                                          cascade="all, delete-orphan")


class Quota(Base):
    __tablename__ = "quotas"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"),
                                               primary_key=True)
    daily_audio_limit_seconds: Mapped[int] = mapped_column(default=600)
    daily_token_limit: Mapped[int] = mapped_column(default=200_000)
    monthly_audio_limit_seconds: Mapped[int] = mapped_column(default=18_000)
    enabled: Mapped[bool] = mapped_column(default=True)
    user: Mapped[User] = relationship(back_populates="quota")


class UsageDaily(Base):
    __tablename__ = "usage_daily"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"),
                                               primary_key=True)
    day: Mapped["datetime.date"] = mapped_column(primary_key=True)
    audio_seconds_used: Mapped[int] = mapped_column(default=0)
    input_tokens_used: Mapped[int] = mapped_column(default=0)
    output_tokens_used: Mapped[int] = mapped_column(default=0)
    est_cost_usd: Mapped[float] = mapped_column(default=0)
```

`AllowedEmail` and `RefreshToken` follow the same pattern (see schema §3); omitted for
brevity but generated identically.

---

## 3. Sources & content

```python
# app/models/source.py
import uuid
from sqlalchemy import Enum, ForeignKey, Integer
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, PKMixin, TimestampMixin
from app.models.enums import SourceStatus, Visibility


class Source(Base, PKMixin, TimestampMixin):
    __tablename__ = "sources"
    kind: Mapped[str] = mapped_column(default="material")  # material | original (doc 18 §7)
    parent_source_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("sources.id", ondelete="SET NULL"))  # a slice's once-uploaded original
    file_name: Mapped[str]
    file_hash: Mapped[str]
    mime_type: Mapped[str]
    gcs_path: Mapped[str]
    lesson: Mapped[int | None]
    title: Mapped[str | None]
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    visibility: Mapped[Visibility] = mapped_column(
        Enum(Visibility, name="visibility", create_type=False), default=Visibility.shared)
    jlpt: Mapped[str | None] = mapped_column(default="N4")
    pages: Mapped[int | None]
    status: Mapped[SourceStatus] = mapped_column(
        Enum(SourceStatus, name="source_status", create_type=False), default=SourceStatus.pending)
    error: Mapped[str | None]
    chunk_count: Mapped[int] = mapped_column(default=0)
    superseded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sources.id"))
    ingested_at: Mapped["datetime | None"]
```

```python
# app/models/content.py  (kanji shown; vocab/grammar/examples/exercises analogous to schema §5)
from sqlalchemy import ARRAY, String, Boolean
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, TimestampMixin


class Kanji(Base, TimestampMixin):
    __tablename__ = "kanji"
    char: Mapped[str] = mapped_column(primary_key=True)
    on_yomi: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    kun_yomi: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    meaning_id: Mapped[str | None]
    meaning_en: Mapped[str | None]
    strokes: Mapped[int | None]
    jlpt: Mapped[str | None]
    pitch: Mapped[str | None]
    mnemonic: Mapped[str | None]
    mnemonic_edited: Mapped[bool] = mapped_column(Boolean, default=False)
```

---

## 4. SRS (cards carry the tricky bits)

```python
# app/models/srs.py
import uuid
from datetime import datetime
from sqlalchemy import Enum, ForeignKey, Boolean, CheckConstraint, Index, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, PKMixin, TimestampMixin
from app.models.enums import CardType


class Card(Base, PKMixin, TimestampMixin):
    __tablename__ = "cards"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    deck_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("decks.id", ondelete="SET NULL"))
    card_type: Mapped[CardType] = mapped_column(Enum(CardType, name="card_type", create_type=False))
    # polymorphic refs — exactly one non-null (enforced by check constraint)
    ref_kanji: Mapped[str | None] = mapped_column(ForeignKey("kanji.char", ondelete="CASCADE"))
    ref_vocab: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("vocab.id", ondelete="CASCADE"))
    ref_grammar: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("grammar_points.id", ondelete="CASCADE"))
    origin: Mapped[str | None]
    fsrs_state: Mapped[dict] = mapped_column(JSONB)        # {stability,difficulty,state,reps,lapses,last_review}
    due: Mapped[datetime] = mapped_column(server_default=func.now())
    suspended: Mapped[bool] = mapped_column(Boolean, default=False)

    __table_args__ = (
        CheckConstraint(
            "(ref_kanji IS NOT NULL)::int + (ref_vocab IS NOT NULL)::int "
            "+ (ref_grammar IS NOT NULL)::int <= 1",
            name="single_ref",
        ),
        Index("ix_cards_user_due", "user_id", "due", postgresql_where=~mapped_column("suspended").bool_op),
    )
```

> **Note on partial indexes & the due-queue:** the `WHERE NOT suspended` partial index and
> the per-content unique indexes (`uq_cards_user_{kanji,vocab,grammar}`) are written by hand
> in the Alembic migration — autogenerate doesn't always emit partial-index predicates.
> Keep the ORM `Index(...)` and the migration in sync; the schema doc is authoritative.

`ReviewLog`, `Deck`, `Session`, `Message`, `Feedback`, `DrillSet`, `DrillItem` map directly
from schema §6–§7 with the same mixins; `Feedback.errors/suggestions/underused_words` and
`Session.*` use `JSONB`/`ARRAY` as in the DDL.

---

## 5. Rules

- **Never serialize ORM objects over the wire.** Convert to Pydantic DTOs
  ([`07-pydantic-schemas.md`](07-pydantic-schemas.md)) in the service/router layer.
- **No lazy I/O in async.** Use `selectinload`/explicit loads in repositories; default
  `lazy="raise"` on relationships to catch accidental lazy loads.
- **Enums are shared** with the DB (`create_type=False`); never let SQLAlchemy own enum
  creation — migrations do (schema §2).
- **`fsrs_state` is opaque to the DB** — its shape is owned by the FSRS service
  ([`24-srs-fsrs-service.md`](24-srs-fsrs-service.md)).

## 6. Open questions / to verify
- Confirm `uuid_utils` vs a DB-side `uuidv7()` function for PK default (affces bulk insert in ingest).
- Whether to model `vocab`/`grammar`/`examples` evidence-chunk as a typed UUID FK-less column
  (a `chunks.id`) — a plain `uuid`, no FK: chunk ids are content-stable uuid5 and a re-ingest
  may replace rows (ADR-018). `Chunk` itself is mapped in `app/models/source.py` (doc 09 §1).

> Next: [`07-pydantic-schemas.md`](07-pydantic-schemas.md).

"""Identity, access-control and quota models.

Columns mirror the existing migrations (0003_users … 0007_refresh_tokens) exactly. The DB stores
`role`/`ui_lang` as plain text (no PG enum types), and the user/quota/usage tables carry no FK
constraints in the migrations — so we keep plain `String`/`uuid` columns here (matching
`source.py`) rather than ORM `ForeignKey`/`Enum`, and query relationships explicitly in repos.
"""
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import BigInteger, Boolean, Date, DateTime, Integer, Numeric, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, PKMixin
from app.models.enums import UiLang, UserRole


class User(Base, PKMixin):
    """A provisioned user (created on first allowlisted Google login)."""

    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String, unique=True)
    display_name: Mapped[str | None] = mapped_column(String)
    role: Mapped[str] = mapped_column(String, default=UserRole.learner, server_default="learner")
    ui_lang: Mapped[str] = mapped_column(String, default=UiLang.id, server_default="id")
    timezone: Mapped[str | None] = mapped_column(String)  # IANA; defines the local day boundary
    photo_path: Mapped[str | None] = mapped_column(String)  # GCS object key for the avatar
    google_sub: Mapped[str | None] = mapped_column(String, unique=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=func.true())
    # Open map of first-run UI state remembered server-side: `{step_key: <seen/state>}` (per-page
    # intro banners today, a future onboarding tour later). Truthy value = dismissed/done → hide.
    onboarding: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )
    # Cross-device prefs (kanji smart order, etc.) — not first-run onboarding banners.
    preferences: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AllowedEmail(Base):
    """Allowlist gate — canonical in the DB; the ALLOWED_EMAILS env only seeds it."""

    __tablename__ = "allowed_emails"

    email: Mapped[str] = mapped_column(String, primary_key=True)
    role: Mapped[str] = mapped_column(String, default=UserRole.learner, server_default="learner")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Quota(Base):
    """Per-user limits (1:1 with users)."""

    __tablename__ = "quotas"

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    daily_audio_limit_seconds: Mapped[int] = mapped_column(
        Integer, default=600, server_default="600"
    )
    daily_token_limit: Mapped[int] = mapped_column(
        BigInteger, default=200_000, server_default="200000"
    )
    monthly_audio_limit_seconds: Mapped[int] = mapped_column(
        Integer, default=18_000, server_default="18000"
    )
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default=func.true())
    # Live tutor activation + optional per-user session length (spec 004c, ADR-020). **Deferred**
    # and with no Python-side default on purpose: an ordinary load or insert of a quota row never
    # names these columns, so the code keeps working on a database that has not run migration
    # 0061 yet. Read and write them only through `TutorAccessRepo`.
    tutor_engine: Mapped[str] = mapped_column(String, server_default="classic", deferred=True)
    tutor_session_secs: Mapped[int | None] = mapped_column(Integer, nullable=True, deferred=True)
    # Exam practice switch (spec 005). Deferred for the same reason as the tutor columns: the code
    # must keep working before migration 0062 runs. Read and write it only through `ExamAccessRepo`.
    exam_access: Mapped[bool] = mapped_column(Boolean, server_default=func.false(), deferred=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class UsageDaily(Base):
    """One row per user per day (a new day = a new row; no reset cron)."""

    __tablename__ = "usage_daily"

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    audio_seconds_used: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    input_tokens_used: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    output_tokens_used: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    est_cost_usd: Mapped[Decimal] = mapped_column(Numeric(10, 4), default=0, server_default="0")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class RefreshToken(Base, PKMixin):
    """Opaque, rotating refresh token. We store only the hash; reuse revokes the whole family."""

    __tablename__ = "refresh_tokens"

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    family_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    token_hash: Mapped[str] = mapped_column(String)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

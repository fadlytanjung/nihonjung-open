"""Admin dashboard DTOs (usage / quota — doc 15 §2)."""
import uuid
from datetime import date

from pydantic import BaseModel, Field


class UsageRowOut(BaseModel):
    user_id: uuid.UUID
    display_name: str | None = None
    email: str
    audio_seconds: int
    tokens_in: int
    tokens_out: int
    est_cost_usd: float


class TutorAccessRow(BaseModel):
    """One user's tutor settings (spec 004c): which engine, and an optional session length."""

    user_id: uuid.UUID
    email: str
    display_name: str | None = None
    tutor_engine: str = "classic"
    tutor_session_secs: int | None = None  # None = the global default


class TutorAccessOut(BaseModel):
    live_enabled: bool  # the global switch; when false every user is classic whatever their row says
    migrated: bool = True  # false → migration 0061 has not run on this database; nothing can be saved
    default_session_secs: int
    items: list[TutorAccessRow]


class TutorAccessPatch(BaseModel):
    tutor_engine: str | None = None
    tutor_session_secs: int | None = None
    clear_session_secs: bool = False  # true → back to the global default


class ExamAccessRow(BaseModel):
    """One user's exam-practice switch (spec 005). Admins have access whatever the flag says."""

    user_id: uuid.UUID
    email: str
    display_name: str | None = None
    role: str = "learner"
    exam_access: bool = False


class ExamAccessOut(BaseModel):
    migrated: bool = True  # false → migration 0062 has not run on this database; nothing can be saved
    items: list[ExamAccessRow]


class ExamAccessPatch(BaseModel):
    exam_access: bool


class UsageTotalsOut(BaseModel):
    audio_seconds: int
    tokens_in: int
    tokens_out: int
    est_cost_usd: float


class AdminUsageOut(BaseModel):
    ceiling_usd: float
    from_date: date = Field(serialization_alias="from")
    to_date: date = Field(serialization_alias="to")
    items: list[UsageRowOut]
    total: int
    totals: UsageTotalsOut

    model_config = {"populate_by_name": True}

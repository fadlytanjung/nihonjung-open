"""User-facing DTOs (never serialize ORM rows directly)."""
import uuid
from typing import Any

from pydantic import BaseModel, Field


class UserPublic(BaseModel):
    id: uuid.UUID
    email: str
    display_name: str | None = None
    role: str
    ui_lang: str
    photo_url: str | None = None


class UsageBreakdownItem(BaseModel):
    operation: str
    tokens: int
    audio_seconds: int


class MeQuota(BaseModel):
    """Learner-facing quota snapshot from `/me` — used for genki meters + UI gating."""

    enabled: bool = True  # false = admin bypass (limits not enforced server-side)
    daily_audio_limit_seconds: int
    daily_token_limit: int
    audio_seconds_used_today: int
    tokens_used_today: int
    monthly_audio_limit_seconds: int
    audio_seconds_used_month: int
    remaining_tokens: int
    remaining_audio_seconds: int
    breakdown: list[UsageBreakdownItem] = []


class MeResponse(BaseModel):
    id: uuid.UUID
    email: str
    display_name: str | None = None
    role: str
    ui_lang: str
    timezone: str | None = None
    photo_url: str | None = None  # freshly GCS-signed each call; expiry tracks the access token
    # First-run UI state (per-page intro banners now, onboarding tour later). `{key: true}` =
    # the user has dismissed/completed that step → the client hides it. Absent/false = show.
    onboarding: dict[str, Any] = Field(default_factory=dict)
    # Synced learner prefs (`kanji_smart_order`, …) — survives login on any device.
    preferences: dict[str, Any] = Field(default_factory=dict)
    quota: MeQuota
    # Which tutor engine this user's next session runs on (spec 004c). The server decides again at
    # session open; this only tells the client which audio layer to load.
    tutor_engine: str = "classic"
    tutor_session_secs: int = 180
    # Exam practice (spec 005): admins always; learners when an admin enabled it. The client shows
    # the exam entry only when true; every `/exam/*` route checks again.
    exam_access: bool = False


class ProfileUpdate(BaseModel):
    """PATCH /me — all fields optional; only provided ones are applied."""

    display_name: str | None = None
    ui_lang: str | None = None
    timezone: str | None = None  # IANA, e.g. Asia/Kuala_Lumpur (captured from the browser)


class OnboardingPatch(BaseModel):
    """PATCH /me/onboarding — shallow-merged into the user's `onboarding` map. Open-ended so the
    same endpoint serves both the intro banners (`{"profile": true}`) and a future step-based tour.
    """

    steps: dict[str, Any] = Field(default_factory=dict)


class PreferencesPatch(BaseModel):
    """PATCH /me/preferences — shallow-merged into the user's `preferences` map."""

    prefs: dict[str, Any] = Field(default_factory=dict)

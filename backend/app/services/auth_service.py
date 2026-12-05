"""Auth orchestration: Google credential verification, allowlist gate, provisioning, JWT
minting, and rotating-refresh handling (implements F9 / doc 11)."""
import contextlib
import logging
import uuid
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.core.security import (
    GoogleVerifier,
    hash_refresh,
    mint_access,
    new_refresh,
)
from app.db.base import uuid7
from app.models import Quota, User
from app.models.enums import UiLang, UserRole
from app.providers.storage import GcsStorage
from app.repositories.quota_repo import QuotaRepo
from app.repositories.token_repo import TokenRepo
from app.repositories.exam_access_repo import ExamAccessRepo
from app.repositories.tutor_access_repo import TutorAccessRepo
from app.repositories.usage_repo import UsageRepo
from app.repositories.user_repo import UserRepo
from app.services.exam_access import has_exam_access
from app.services.tutor_access import effective_engine, session_secs
from app.schemas.auth import LoginResponse, TokenResponse
from app.schemas.user import MeQuota, MeResponse, UsageBreakdownItem, UserPublic
from app.utils.time import local_today, resolve_tz

log = logging.getLogger(__name__)


class AuthService:
    def __init__(
        self, session: AsyncSession, settings: Settings, verifier: GoogleVerifier | None = None
    ):
        self.s = session
        self.settings = settings
        self.verifier = verifier or GoogleVerifier(
            settings.google_oauth_client_id, settings.google_oauth_client_secret
        )
        self.users = UserRepo(session)
        self.quotas = QuotaRepo(session)
        self.usage = UsageRepo(session)
        self.tokens = TokenRepo(session)

    # ── login ────────────────────────────────────────────────────────────────
    async def google_login(self, credential: str, timezone: str | None = None) -> LoginResponse:
        """Login from a Google ID-token credential (GIS One-Tap / raw id_token)."""
        claims = await self.verifier.verify(credential)
        return await self._login_from_claims(claims, timezone=timezone)

    async def google_exchange(
        self, code: str, redirect_uri: str, timezone: str | None = None
    ) -> LoginResponse:
        """Login from a Google authorization code (FE redirect flow): exchange then verify."""
        claims = await self.verifier.exchange_and_verify(code, redirect_uri)
        return await self._login_from_claims(claims, timezone=timezone)

    async def _login_from_claims(
        self, claims: dict, *, timezone: str | None = None
    ) -> LoginResponse:
        email = claims["email"].lower()

        user = await self.users.get_by_google_sub(claims["sub"]) or await self.users.get_by_email(
            email
        )
        if user is None:
            role = UserRole.admin if email in self.settings.admin_emails_list else UserRole.learner
            user = User(
                email=email,
                google_sub=claims["sub"],
                display_name=claims.get("name"),
                role=str(role),
                ui_lang=str(UiLang.id),
            )
            await self.users.add(user)
            await self._ensure_quota(user.id)
        else:
            if not user.google_sub:
                user.google_sub = claims["sub"]
            if claims.get("name"):
                user.display_name = claims["name"]
            # Update role if email is in admin list
            if email in self.settings.admin_emails_list:
                user.role = str(UserRole.admin)
            await self._ensure_quota(user.id)

        if timezone:
            user.timezone = timezone
        # First login copies the (expiring) Google avatar into our GCS; best-effort.
        await self._ensure_profile_photo(user, claims.get("picture"))

        await self.users.touch_last_login(user.id)
        access = mint_access(user, self.settings)
        raw_refresh = await self._issue_refresh(user.id, family_id=uuid7())
        await self.s.commit()

        return LoginResponse(
            access_token=access,
            refresh_token=raw_refresh,
            expires_in=self.settings.jwt_access_ttl_minutes * 60,
            user=UserPublic(
                id=user.id,
                email=user.email,
                display_name=user.display_name,
                role=user.role,
                ui_lang=user.ui_lang,
                photo_url=await self._photo_url(user, fallback=claims.get("picture")),
            ),
        )

    # ── refresh (rotation + theft detection) ──────────────────────────────────
    async def refresh(self, raw_refresh: str) -> TokenResponse:
        rec = await self.tokens.by_hash(hash_refresh(raw_refresh))
        now = datetime.now(UTC)
        if rec is None or rec.revoked_at is not None or rec.expires_at < now:
            # reuse of a revoked/expired token ⇒ theft signal → revoke the whole family
            if rec is not None:
                await self.tokens.revoke_family(rec.family_id)
                await self.s.commit()
            raise AppError("unauthenticated", 401, "Refresh rejected")

        await self.tokens.revoke(rec.id)  # one-time use
        new_raw = await self._issue_refresh(rec.user_id, family_id=rec.family_id)
        user = await self.users.get_by_id(rec.user_id)
        if user is None:
            raise AppError("unauthenticated", 401, "Refresh rejected")
        access = mint_access(user, self.settings)
        await self.s.commit()
        return TokenResponse(
            access_token=access,
            refresh_token=new_raw,
            expires_in=self.settings.jwt_access_ttl_minutes * 60,
        )

    async def logout(self, raw_refresh: str) -> None:
        rec = await self.tokens.by_hash(hash_refresh(raw_refresh))
        if rec is not None:
            await self.tokens.revoke_family(rec.family_id)
            await self.s.commit()

    # ── /me ───────────────────────────────────────────────────────────────────
    async def get_me(self, user_id: uuid.UUID) -> MeResponse:
        user = await self.users.get_by_id(user_id)
        if user is None:
            raise AppError("not_found", 404, "User not found")
        quota = await self._ensure_quota(user_id)
        # Tutor engine for this user (spec 004c). Never let it break /me: anything unexpected
        # (an unmigrated database, a test double) means the classic engine.
        user_engine, user_secs = "classic", None
        try:
            user_engine, user_secs = await TutorAccessRepo(self.s).get(user_id)
        except Exception:  # noqa: BLE001
            pass
        # Exam practice (spec 005): same rule as the tutor columns — never let it break /me.
        exam_flag: bool | None = None
        if user.role != str(UserRole.admin):
            try:
                exam_flag = await ExamAccessRepo(self.s).get(user_id)
            except Exception:  # noqa: BLE001
                exam_flag = None
        tz = resolve_tz(user.timezone, self.settings.default_timezone)
        today = local_today(tz)
        usage_today = await self.usage.get_today(user_id, today)
        month_audio = await self.usage.month_audio_seconds(user_id, today)
        breakdown_raw = (
            await self.usage.daily_breakdown(user_id, today, user.timezone)
            if user.role == str(UserRole.admin)
            else []
        )
        tokens_used = (
            (usage_today.input_tokens_used + usage_today.output_tokens_used) if usage_today else 0
        )
        audio_today = usage_today.audio_seconds_used if usage_today else 0
        remaining_tokens = (
            max(0, quota.daily_token_limit - tokens_used)
            if quota.enabled
            else quota.daily_token_limit
        )
        remaining_audio = (
            min(
                quota.daily_audio_limit_seconds - audio_today,
                quota.monthly_audio_limit_seconds - month_audio,
            )
            if quota.enabled
            else quota.daily_audio_limit_seconds
        )
        return MeResponse(
            id=user.id,
            email=user.email,
            display_name=user.display_name,
            role=user.role,
            ui_lang=user.ui_lang,
            timezone=user.timezone,
            photo_url=await self._photo_url(user),
            onboarding=dict(user.onboarding or {}),
            preferences=dict(user.preferences or {}),
            quota=MeQuota(
                enabled=quota.enabled,
                daily_audio_limit_seconds=quota.daily_audio_limit_seconds,
                daily_token_limit=quota.daily_token_limit,
                audio_seconds_used_today=audio_today,
                tokens_used_today=tokens_used,
                monthly_audio_limit_seconds=quota.monthly_audio_limit_seconds,
                audio_seconds_used_month=month_audio,
                remaining_tokens=remaining_tokens,
                remaining_audio_seconds=max(0, remaining_audio),
                breakdown=[UsageBreakdownItem(**row) for row in breakdown_raw],
            ),
            tutor_engine=effective_engine(
                live_enabled=self.settings.tutor_live_enabled, user_engine=user_engine
            ),
            tutor_session_secs=session_secs(
                default_secs=self.settings.tutor_session_secs, user_secs=user_secs
            ),
            exam_access=has_exam_access(role=str(user.role), flag=exam_flag),
        )

    async def update_profile(
        self,
        user_id: uuid.UUID,
        *,
        display_name: str | None = None,
        ui_lang: str | None = None,
        timezone: str | None = None,
    ) -> MeResponse:
        """PATCH /me — apply provided fields, then return the fresh /me snapshot.

        Language is **server-authoritative**: when `ui_lang` actually changes we emit a
        `user.preferences_changed` sync notification so the learner's *other* connected devices
        re-read `/me` and switch language live (doc 35) — no more per-device localStorage drift."""
        prev = await self.users.get_by_id(user_id)
        prev_lang = prev.ui_lang if prev else None
        await self.users.update_profile(
            user_id, display_name=display_name, ui_lang=ui_lang, timezone=timezone
        )
        await self.s.commit()
        if ui_lang is not None and ui_lang != prev_lang:
            from app.services.notification_service import NotificationService

            with contextlib.suppress(Exception):  # realtime sync is best-effort, never fails PATCH
                await NotificationService(self.s).emit(
                    user_id=user_id,
                    type="user.preferences_changed",
                    data={"ui_lang": ui_lang},
                    priority="sync",
                )
        return await self.get_me(user_id)

    async def merge_onboarding(
        self, user_id: uuid.UUID, steps: dict[str, object]
    ) -> MeResponse:
        """Mark onboarding step(s) as seen/done (e.g. dismissing an intro banner). Shallow-merges
        into the user's `onboarding` map and returns the fresh `/me` so the client cache updates."""
        await self.users.merge_onboarding(user_id, steps)
        await self.s.commit()
        return await self.get_me(user_id)

    async def merge_preferences(
        self, user_id: uuid.UUID, prefs: dict[str, object]
    ) -> MeResponse:
        """Persist cross-device learner prefs (e.g. kanji smart order)."""
        await self.users.merge_preferences(user_id, prefs)
        await self.s.commit()
        return await self.get_me(user_id)

    # ── profile photo (Google avatar → our GCS) ───────────────────────────────
    async def _ensure_profile_photo(self, user: User, picture_url: str | None) -> None:
        """Copy the (expiring) Google avatar into our GCS on first login. Never blocks login."""
        if user.photo_path or not picture_url or not self.settings.gcs_bucket:
            return
        key = f"avatars/{user.id}.jpg"
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(picture_url)
                resp.raise_for_status()
                data, ctype = resp.content, resp.headers.get("content-type", "image/jpeg")
            if await GcsStorage().upload(key, data, ctype):
                user.photo_path = key
        except Exception:  # noqa: BLE001 — avatar is cosmetic; a failure must not fail login
            log.warning("avatar fetch/store failed for user %s", user.id, exc_info=True)

    async def _photo_url(self, user: User, *, fallback: str | None = None) -> str | None:
        """A fresh GCS signed URL for the stored avatar (expiry = access-token TTL), else fallback.

        Re-signed on every login / refresh-triggered /me call, so the URL never outlives the JWT.
        """
        if not user.photo_path:
            return fallback
        try:
            # Avatars are low-sensitivity; longer TTL avoids blank photos when /me is cached between visits.
            return await GcsStorage().signed_url(user.photo_path, expiration=7 * 24 * 3600)
        except Exception:  # noqa: BLE001
            log.warning("avatar signing failed for user %s", user.id, exc_info=True)
            return fallback

    # ── startup seed (idempotent) ─────────────────────────────────────────────
    async def seed_allowlist(self) -> None:
        admins = self.settings.admin_emails_list
        for email in self.settings.allowed_emails_list | admins:
            role = UserRole.admin if email in admins else UserRole.learner
            existing = await self.users.allowed_email_get(email)
            if existing is None:
                await self.users.allowed_email_add(email, str(role))
            elif role == UserRole.admin and existing.role != str(UserRole.admin):
                existing.role = str(UserRole.admin)
        await self._ensure_dev_owner()
        await self.s.commit()

    # ── helpers ───────────────────────────────────────────────────────────────
    async def _ensure_quota(self, user_id: uuid.UUID, *, enabled: bool = True) -> Quota:
        quota = await self.quotas.get(user_id)
        if quota is None:
            quota = await self.quotas.add(
                Quota(
                    user_id=user_id,
                    daily_audio_limit_seconds=self.settings.default_daily_audio_limit_seconds,
                    daily_token_limit=self.settings.default_daily_token_limit,
                    monthly_audio_limit_seconds=self.settings.default_monthly_audio_limit_seconds,
                    enabled=enabled,
                )
            )
        return quota

    async def _issue_refresh(self, user_id: uuid.UUID, *, family_id: uuid.UUID) -> str:
        raw = new_refresh()
        await self.tokens.create(
            user_id=user_id,
            family_id=family_id,
            token_hash=hash_refresh(raw),
            expires_at=datetime.now(UTC) + timedelta(days=self.settings.jwt_refresh_ttl_days),
        )
        return raw

    async def _ensure_dev_owner(self) -> None:
        """Ensure the fixed dev owner user exists (ingestion stamps sources.owner_id with it)."""
        owner_id = uuid.UUID(self.settings.dev_owner_id)
        if await self.users.get_by_id(owner_id) is not None:
            return
        owner_email = self.settings.owner_seed_email
        if await self.users.get_by_email(owner_email) is not None:
            return
        owner = User(
            id=owner_id,
            email=owner_email,
            display_name="Owner",
            role=str(UserRole.admin),
            ui_lang=str(UiLang.id),
        )
        await self.users.add(owner)
        await self._ensure_quota(owner_id, enabled=False)

"""Quota engine (F10) — the cost defense.

Two-phase enforcement: callers `pre_check` before a metered call, then `record_*` the actual
usage after. `enabled=False` on a quota row means *bypass* (used for the admin/owner). Used by
metered feature routes (next session); the engine lives here so features just call it.
"""
import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.models import UsageEvent
from app.repositories.quota_repo import QuotaRepo
from app.repositories.usage_repo import UsageRepo
from app.repositories.user_repo import UserRepo
from app.utils.time import local_today, resolve_tz

# Gemini 3.1 Flash Lite official API pricing per 1M tokens
_PRICE_IN_PER_MTOK = Decimal("0.25")
_PRICE_OUT_PER_MTOK = Decimal("1.50")

# Google Text-to-Speech Chirp 3 HD: $30 per 1M characters → $0.03 per 1K (ADR-019)
_TTS_USD_PER_KCHAR = Decimal("0.03")

# Google Speech-to-Text v2 standard/streaming: $0.016 per minute → ~$0.000267 per second
_STT_USD_PER_SEC = Decimal("0.000267")


class QuotaService:
    def __init__(self, session: AsyncSession, settings: Settings):
        self.s = session
        self.settings = settings
        self.quotas = QuotaRepo(session)
        self.usage = UsageRepo(session)
        self.users = UserRepo(session)

    async def _user_today(self, user_id: uuid.UUID) -> date:
        """The user-LOCAL calendar date — the daily reset boundary (not server UTC)."""
        user = await self.users.get_by_id(user_id)
        tz = resolve_tz(user.timezone if user else None, self.settings.default_timezone)
        return local_today(tz)

    async def pre_check(self, user_id: uuid.UUID, kind: str) -> dict:
        """Raise 429 quota_exceeded if over limit; else return remaining headroom."""
        quota = await self.quotas.get(user_id)
        if quota is None or not quota.enabled:  # no row or bypass → unlimited
            return {}
        today = await self._user_today(user_id)
        usage_today = await self.usage.get_today(user_id, today)

        if kind == "tokens":
            used = (
                (usage_today.input_tokens_used + usage_today.output_tokens_used)
                if usage_today
                else 0
            )
            remaining = max(0, quota.daily_token_limit - used)
            if remaining <= 0:
                raise AppError(
                    "quota_exceeded", 429, "Daily token limit reached", {"remaining_tokens": 0}
                )
            return {"remaining_tokens": remaining}

        if kind == "audio":
            used_today = usage_today.audio_seconds_used if usage_today else 0
            used_month = await self.usage.month_audio_seconds(user_id, today)
            remaining = min(
                quota.daily_audio_limit_seconds - used_today,
                quota.monthly_audio_limit_seconds - used_month,
            )
            if remaining <= 0:
                raise AppError(
                    "quota_exceeded",
                    429,
                    "Audio limit reached",
                    {"remaining_audio_seconds": 0},
                )
            return {"remaining_audio_seconds": remaining}

        raise AppError("internal", 500, f"Unknown quota kind: {kind}")

    async def record_tokens(
        self,
        user_id: uuid.UUID,
        input_tokens: int,
        output_tokens: int,
        *,
        operation: str = "llm",
        model: str | None = None,
        provider: str = "gemini",
        meta: dict | None = None,
    ) -> None:
        """Record an LLM call: append a transactional event AND bump the daily rollup."""
        cost = (
            _PRICE_IN_PER_MTOK * Decimal(input_tokens)
            + _PRICE_OUT_PER_MTOK * Decimal(output_tokens)
        ) / Decimal(1_000_000)
        await self.usage.add_event(
            UsageEvent(
                user_id=user_id,
                provider=provider,
                kind="llm",
                operation=operation,
                model=model,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                total_tokens=input_tokens + output_tokens,
                est_cost_usd=cost,
                meta=meta,
            )
        )
        await self.usage.increment(
            user_id,
            await self._user_today(user_id),
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            est_cost=cost,
        )
        await self.s.commit()

    async def record_audio(
        self,
        user_id: uuid.UUID,
        seconds: int,
        *,
        chars: int = 0,
        operation: str = "tts_speak",
        model: str | None = None,
        provider: str = "google",
        cache_hit: bool = False,
        meta: dict | None = None,
    ) -> int:
        """Record a TTS call: append a transactional event AND bump the daily rollup.

        A cache hit consumes no provider credit, so it logs an event (cost 0) for the audit
        trail but does not count audio seconds against the daily rollup/quota.
        """
        cost = Decimal(0) if cache_hit else (_TTS_USD_PER_KCHAR * Decimal(chars) / Decimal(1000))
        billed_seconds = 0 if cache_hit else seconds
        await self.usage.add_event(
            UsageEvent(
                user_id=user_id,
                provider=provider,
                kind="tts",
                operation=operation,
                model=model,
                audio_chars=0 if cache_hit else chars,
                audio_seconds=billed_seconds,
                est_cost_usd=cost,
                cache_hit=cache_hit,
                meta=meta,
            )
        )
        today = await self._user_today(user_id)
        if billed_seconds == 0 and cost == 0:
            await self.s.commit()
            usage_today = await self.usage.get_today(user_id, today)
            return usage_today.audio_seconds_used if usage_today else 0
        row = await self.usage.increment(
            user_id, today, audio_seconds=billed_seconds, est_cost=cost
        )
        await self.s.commit()
        return row.audio_seconds_used

    async def record_stt(
        self,
        user_id: uuid.UUID,
        seconds: int,
        *,
        chars: int = 0,
        operation: str = "stt_transcribe",
        model: str | None = None,
        provider: str = "google",
        meta: dict | None = None,
    ) -> int:
        """Record an STT call: append a transactional event AND bump the daily rollup.

        STT is billed per second of audio processed.
        """
        cost = _STT_USD_PER_SEC * Decimal(seconds)
        await self.usage.add_event(
            UsageEvent(
                user_id=user_id,
                provider=provider,
                kind="stt",
                operation=operation,
                model=model,
                audio_chars=chars,
                audio_seconds=seconds,
                est_cost_usd=cost,
                meta=meta,
            )
        )
        row = await self.usage.increment(
            user_id, await self._user_today(user_id), audio_seconds=seconds, est_cost=cost
        )
        await self.s.commit()
        return row.audio_seconds_used

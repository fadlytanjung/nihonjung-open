"""Unit tests for QuotaService (pre-check + recording)."""
import uuid
from types import SimpleNamespace

import pytest

from app.core.errors import AppError
from app.models import Quota
from app.services.quota_service import QuotaService
from tests.conftest import FakeQuotaRepo, FakeSession, FakeUsageRepo, make_settings


def _today(audio=0, in_=0, out=0):
    return SimpleNamespace(
        audio_seconds_used=audio, input_tokens_used=in_, output_tokens_used=out
    )


def build_quota(*, quota=None, today=None, month=0) -> QuotaService:
    svc = QuotaService(FakeSession(), make_settings())
    svc.quotas = FakeQuotaRepo()
    if quota is not None:
        svc.quotas.store[quota.user_id] = quota
    svc.usage = FakeUsageRepo()
    svc.usage.today = today
    svc.usage.month = month
    return svc


async def test_tokens_under_limit_returns_remaining():
    uid = uuid.uuid4()
    svc = build_quota(
        quota=Quota(user_id=uid, daily_token_limit=1000, enabled=True),
        today=_today(in_=100, out=100),
    )
    out = await svc.pre_check(uid, "tokens")
    assert out["remaining_tokens"] == 800


async def test_tokens_over_limit_429():
    uid = uuid.uuid4()
    svc = build_quota(
        quota=Quota(user_id=uid, daily_token_limit=100, enabled=True),
        today=_today(in_=100, out=50),
    )
    with pytest.raises(AppError) as e:
        await svc.pre_check(uid, "tokens")
    assert e.value.code == "quota_exceeded"
    assert e.value.status == 429
    assert e.value.details["remaining_tokens"] == 0


async def test_disabled_quota_is_bypass():
    uid = uuid.uuid4()
    svc = build_quota(
        quota=Quota(user_id=uid, daily_token_limit=1, enabled=False),
        today=_today(in_=999, out=999),
    )
    assert await svc.pre_check(uid, "tokens") == {}


async def test_missing_quota_row_is_bypass():
    svc = build_quota()
    assert await svc.pre_check(uuid.uuid4(), "tokens") == {}


async def test_audio_over_limit_429():
    uid = uuid.uuid4()
    svc = build_quota(
        quota=Quota(
            user_id=uid,
            daily_audio_limit_seconds=60,
            monthly_audio_limit_seconds=1000,
            enabled=True,
        ),
        today=_today(audio=60),
        month=60,
    )
    with pytest.raises(AppError) as e:
        await svc.pre_check(uid, "audio")
    assert e.value.details["remaining_audio_seconds"] == 0


async def test_record_tokens_increments_usage():
    uid = uuid.uuid4()
    svc = build_quota()
    await svc.record_tokens(uid, 1000, 500)
    assert svc.usage.increments[0]["in_"] == 1000
    assert svc.usage.increments[0]["out"] == 500


async def test_record_audio_returns_running_total():
    uid = uuid.uuid4()
    svc = build_quota()
    assert await svc.record_audio(uid, 30) == 30


async def test_record_tokens_writes_transactional_event():
    uid = uuid.uuid4()
    svc = build_quota()
    await svc.record_tokens(uid, 1000, 500, operation="kanji_explain", model="gemini-x")
    assert len(svc.usage.events) == 1
    ev = svc.usage.events[0]
    assert ev.operation == "kanji_explain"
    assert ev.model == "gemini-x"
    assert ev.total_tokens == 1500
    assert ev.provider == "gemini" and ev.kind == "llm"


async def test_record_audio_cache_hit_is_free():
    uid = uuid.uuid4()
    svc = build_quota()
    total = await svc.record_audio(uid, 5, chars=12, cache_hit=True)
    assert total == 0  # cached → no quota consumed
    assert svc.usage.increments == []  # daily rollup untouched
    ev = svc.usage.events[0]
    assert ev.cache_hit is True and ev.audio_seconds == 0 and float(ev.est_cost_usd) == 0.0

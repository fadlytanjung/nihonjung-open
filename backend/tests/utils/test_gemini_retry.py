import pytest

from app.utils.gemini_retry import is_gemini_rate_limited, with_gemini_retry


class _Fake429(Exception):
    code = 429


def test_is_gemini_rate_limited_by_code():
    assert is_gemini_rate_limited(_Fake429("x"))


def test_is_gemini_rate_limited_by_message():
    assert is_gemini_rate_limited(RuntimeError("429 RESOURCE_EXHAUSTED"))


@pytest.mark.asyncio
async def test_with_gemini_retry_succeeds_after_rate_limit(monkeypatch):
    calls = 0

    async def fn():
        nonlocal calls
        calls += 1
        if calls < 2:
            raise _Fake429("quota")
        return "ok"

    async def _noop_sleep(_secs: float) -> None:
        return None

    monkeypatch.setattr("app.utils.gemini_retry.asyncio.sleep", _noop_sleep)
    assert await with_gemini_retry(fn, max_attempts=3, base_delay_seconds=0.01) == "ok"
    assert calls == 2


@pytest.mark.asyncio
async def test_with_gemini_retry_non_rate_limit_raises_immediately():
    calls = 0

    async def fn():
        nonlocal calls
        calls += 1
        raise ValueError("bad request")

    with pytest.raises(ValueError, match="bad request"):
        await with_gemini_retry(fn, max_attempts=5)
    assert calls == 1

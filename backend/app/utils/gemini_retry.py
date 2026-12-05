"""Retry helpers for Gemini / google-genai rate limits (429 RESOURCE_EXHAUSTED)."""
from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import Awaitable, Callable
from typing import TypeVar

log = logging.getLogger(__name__)

T = TypeVar("T")


def quota_hint(exc: BaseException) -> str:
    """Extract which Gemini quota was hit (429 bodies often name batch_embed vs generate)."""
    details = getattr(exc, "details", None)
    if isinstance(details, dict):
        err = details.get("error", details)
        if isinstance(err, dict):
            msg = err.get("message", "")
            if msg:
                return str(msg)[:300]
    text = str(exc)
    if "batch_embed" in text.lower() or "Batch embed" in text:
        return (
            "batchEmbedContents RPM (separate from AI Studio 'Gemini Embedding' RPM chart)"
        )
    return text[:300] if len(text) > 300 else text


def is_gemini_rate_limited(exc: BaseException) -> bool:
    code = getattr(exc, "code", None)
    if code == 429:
        return True
    status = getattr(exc, "status_code", None)
    if status == 429:
        return True
    msg = str(exc)
    return "429" in msg or "RESOURCE_EXHAUSTED" in msg or "Too Many Requests" in msg


async def with_gemini_retry(
    fn: Callable[[], Awaitable[T]],
    *,
    max_attempts: int = 6,
    base_delay_seconds: float = 4.0,
    max_delay_seconds: float = 120.0,
) -> T:
    """Run an async Gemini call; backoff and retry on 429."""
    last: BaseException | None = None
    for attempt in range(max_attempts):
        try:
            return await fn()
        except Exception as e:
            last = e
            if not is_gemini_rate_limited(e) or attempt >= max_attempts - 1:
                raise
            delay = min(
                max_delay_seconds,
                base_delay_seconds * (2**attempt) + random.uniform(0, 0.5),
            )
            log.warning(
                "Gemini rate limited (attempt %s/%s), retry in %.1fs — %s",
                attempt + 1, max_attempts, delay, quota_hint(e),
            )
            await asyncio.sleep(delay)
    assert last is not None
    raise last

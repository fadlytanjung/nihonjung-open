"""Who gets which tutor engine, and for how long (spec 004c). Pure rules — no I/O.

The live engine costs two to three times more per session, so it is opt-in twice: a global
switch, and a per-user activation set by an admin. The browser never chooses.
"""
from typing import Literal

Engine = Literal["classic", "live"]

MIN_SESSION_SECS = 60
MAX_SESSION_SECS = 540  # under the provider's ~10-minute connection lifetime (design §9.3)


def effective_engine(*, live_enabled: bool, user_engine: str | None, requested: str | None = None) -> Engine:
    """The engine this session runs on. `requested` can only *decline* live, never obtain it."""
    if not live_enabled or user_engine != "live" or requested == "classic":
        return "classic"
    return "live"


def session_secs(*, default_secs: int, user_secs: int | None) -> int:
    """The user's session length, clamped; the global default when none is set."""
    if user_secs is None:
        return default_secs
    return max(MIN_SESSION_SECS, min(MAX_SESSION_SECS, user_secs))


def validate_patch(engine: str | None, secs: int | None) -> list[str]:
    """Problems with an admin's change, in words for the error message. Empty → apply it."""
    problems = []
    if engine is not None and engine not in ("classic", "live"):
        problems.append("tutor_engine must be 'classic' or 'live'")
    if secs is not None and not (MIN_SESSION_SECS <= secs <= MAX_SESSION_SECS):
        problems.append(f"tutor_session_secs must be between {MIN_SESSION_SECS} and {MAX_SESSION_SECS}")
    return problems

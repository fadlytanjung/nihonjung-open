"""Streak computation unit tests (doc 33 §8 AC table).

Pure, fake-only (no DB) — the repo's UNION/timezone projection is exercised by integration tests
with the feature DB work; here we validate the streak *math* and the dashboard orchestration.
"""
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from app.schemas.dashboard import DashboardOut
from app.services.dashboard_service import DashboardService

TODAY = date(2026, 6, 1)
YDAY = TODAY - timedelta(days=1)


def _streak(days):
    return DashboardService._streak(days, TODAY)


# ── _streak math (AC: single / consecutive / grace / break / dedupe) ───────────
def test_streak_single_day():
    assert _streak([TODAY]) == (1, "active")


def test_streak_consecutive():
    days = [TODAY, TODAY - timedelta(days=1), TODAY - timedelta(days=2)]
    assert _streak(days) == (3, "active")


def test_streak_grace_yesterday_only():
    # activity yesterday, none today → continues (grace), flagged at_risk
    assert _streak([YDAY, YDAY - timedelta(days=1)]) == (2, "at_risk")


def test_streak_break_two_day_gap():
    # last activity 2 days ago → broken
    assert _streak([TODAY - timedelta(days=2)]) == (0, "broken")


def test_streak_internal_gap_stops_run():
    days = [TODAY, TODAY - timedelta(days=1), TODAY - timedelta(days=3)]
    assert _streak(days) == (2, "active")


def test_streak_empty():
    assert _streak([]) == (0, "broken")


# ── _best (personal best run anywhere in history) ──────────────────────────────
def test_best_picks_longest_past_run():
    days = [
        TODAY,  # current run of 1
        TODAY - timedelta(days=10),
        TODAY - timedelta(days=11),
        TODAY - timedelta(days=12),
        TODAY - timedelta(days=13),  # past run of 4
    ]
    assert DashboardService._best(days) == 4


# ── dashboard() orchestration (incl. tz + daily goal) ──────────────────────────
class _FakeDashboardRepo:
    def __init__(self, days, reviews_today):
        self._days = days
        self._reviews = reviews_today
        self.seen_tz: str | None = None

    async def distinct_activity_days(self, uid, tz_name, *, kanji_round, translator_min_turns):
        self.seen_tz = tz_name
        self.seen_thresholds = (kanji_round, translator_min_turns)
        return self._days

    async def reviews_on(self, uid, day, tz_name):
        return self._reviews

    async def total_xp(self, uid):
        return 840

    async def xp_on(self, uid, day, tz_name):
        return 30


class _FakeUserRepo:
    def __init__(self, tz):
        self._tz = tz

    async def get_by_id(self, uid):
        return SimpleNamespace(id=uid, timezone=self._tz)


@pytest.mark.asyncio
async def test_dashboard_uses_user_tz_and_session_goal():
    from app.utils.time import local_today, resolve_tz

    tz = resolve_tz("Asia/Kuala_Lumpur", "Asia/Singapore")
    today = local_today(tz)
    repo = _FakeDashboardRepo(days=[today], reviews_today=2)
    users = _FakeUserRepo(tz="Asia/Kuala_Lumpur")
    settings = SimpleNamespace(
        default_timezone="Asia/Singapore", session_card_count=15, translator_streak_min_turns=2
    )
    svc = DashboardService(repo, users, settings)

    out = await svc.dashboard(uid="00000000-0000-7000-8000-000000000009")

    assert isinstance(out, DashboardOut)
    assert repo.seen_tz == "Asia/Kuala_Lumpur"  # validated user tz reaches the SQL projection
    assert out.daily_goal == 15
    assert out.cards_done_today == 2
    assert out.total_xp == 840
    assert out.xp_today == 30
    assert out.streak == 1 and out.streak_state == "active"


@pytest.mark.asyncio
async def test_dashboard_falls_back_to_default_tz_when_user_unset():
    repo = _FakeDashboardRepo(days=[], reviews_today=0)
    users = _FakeUserRepo(tz=None)
    settings = SimpleNamespace(
        default_timezone="Asia/Singapore", session_card_count=3, translator_streak_min_turns=2
    )
    svc = DashboardService(repo, users, settings)

    out = await svc.dashboard(uid="00000000-0000-7000-8000-000000000009")

    assert repo.seen_tz == "Asia/Singapore"
    assert out.streak == 0 and out.streak_state == "broken"
    assert out.daily_goal == 3

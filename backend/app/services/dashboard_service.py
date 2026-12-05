"""Dashboard / streak computation (doc 33).

The 🔥 streak = consecutive LOCAL days, up to today with a one-day grace, on which the learner
did any streak-qualifying activity (a review_log or a sessions row — translator included even
though it grants no XP). Server-authoritative; the client just renders the result.
"""
import uuid
from datetime import date, timedelta
from typing import Literal

from app.core.config import Settings
from app.repositories.dashboard_repo import DashboardRepo
from app.repositories.user_repo import UserRepo
from app.schemas.dashboard import DashboardOut, DayActivity
from app.utils.time import local_today, resolve_tz


class DashboardService:
    def __init__(self, repo: DashboardRepo, users: UserRepo, settings: Settings):
        self.repo = repo
        self.users = users
        self.settings = settings

    async def dashboard(self, uid: uuid.UUID) -> DashboardOut:
        user = await self.users.get_by_id(uid)
        tz = resolve_tz(user.timezone if user else None, self.settings.default_timezone)
        tz_name = tz.key  # validated IANA name → safe for Postgres AT TIME ZONE
        today = local_today(tz)

        days = await self.repo.distinct_activity_days(
            uid,
            tz_name,
            kanji_round=self.settings.session_card_count,
            translator_min_turns=self.settings.translator_streak_min_turns,
        )  # unique, desc — only days that cleared a daily achievement
        streak, state = self._streak(days, today)
        cards_done = await self.repo.reviews_on(uid, today, tz_name)
        total_xp = await self.repo.total_xp(uid)
        xp_today = await self.repo.xp_on(uid, today, tz_name)
        return DashboardOut(
            streak=streak,
            streak_state=state,
            streak_best=self._best(days),
            daily_goal=self.settings.session_card_count,
            cards_done_today=cards_done,
            total_xp=total_xp,
            xp_today=xp_today,
            week=self._week(days, today),
        )

    @staticmethod
    def _week(days: list[date], today: date) -> list[DayActivity]:
        """Mon→Sun of the local week containing `today`, each flagged active (for the calendar)."""
        active = set(days)
        monday = today - timedelta(days=today.weekday())
        return [
            DayActivity(date=(d := monday + timedelta(days=i)).isoformat(), active=d in active)
            for i in range(7)
        ]

    @staticmethod
    def _streak(
        days: list[date], today: date
    ) -> tuple[int, Literal["active", "at_risk", "broken"]]:
        """Count the run ending today|yesterday (grace); a 2+ day gap breaks it (doc §4-5)."""
        if not days or days[0] not in (today, today - timedelta(days=1)):
            return 0, "broken"
        streak, cursor = 0, days[0]
        for d in days:
            if d == cursor:
                streak += 1
                cursor -= timedelta(days=1)
            elif d < cursor:
                break  # a gap → stop
        return streak, ("active" if days[0] == today else "at_risk")

    @staticmethod
    def _best(days: list[date]) -> int:
        """Longest consecutive run anywhere in the (unique, desc) activity history."""
        if not days:
            return 0
        best = run = 1
        for prev, cur in zip(days, days[1:], strict=False):
            run = run + 1 if prev - cur == timedelta(days=1) else 1
            best = max(best, run)
        return best

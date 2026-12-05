"""Dashboard DTOs (doc 33 §6). Streak is server-authoritative; the client only renders it."""
from typing import Literal

from pydantic import BaseModel


class DayActivity(BaseModel):
    date: str  # local calendar date, ISO yyyy-mm-dd
    active: bool  # had a streak-qualifying activity that day


class DashboardOut(BaseModel):
    streak: int
    streak_state: Literal["active", "at_risk", "broken"]  # at_risk = active yesterday, none today
    streak_best: int  # personal best run, for a gentle nudge
    daily_goal: int  # cards in a session (SESSION_CARD_COUNT)
    cards_done_today: int  # reviews logged in the user's local today
    total_xp: int  # lifetime XP (reviews + lesson attempts; server-authoritative)
    xp_today: int  # XP earned in the user's local today
    week: list[DayActivity]  # Mon→Sun of the user's current local week (for the streak calendar)

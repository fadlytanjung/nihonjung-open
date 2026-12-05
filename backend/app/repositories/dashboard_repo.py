"""Dashboard reads — streak / activity day projections (doc 33).

Streak is server-authoritative: it unions the two activity tables (`review_logs` + `sessions`),
projects each timestamp to the learner's LOCAL calendar date, and dedupes. Translator/tutor
sessions count even without XP, so the union (not a review-only query) is the source of truth.
"""
import uuid
from datetime import date

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


class DashboardRepo:
    def __init__(self, session: AsyncSession):
        self.s = session

    async def distinct_activity_days(
        self, uid: uuid.UUID, tz_name: str, *, kanji_round: int, translator_min_turns: int
    ) -> list[date]:
        """Distinct local-calendar days that cleared a **daily achievement**, newest first.

        A day only qualifies once the learner hits a real goal — not on the first incidental
        token/second of usage (doc 33):

          • **kanji** — a day with ``>= :round`` card reviews (one full round)
          • **lessons** — a day on which a lesson PART was completed (a finished
            ``study_sessions`` row with ``kind = 'lesson'``) — the stepwise "finished a unit of
            work" achievement (doc 42)
          • **translator** — a day with ``>= :tturns`` translated turns (one ``usage_events`` row
            with ``operation = 'translator'`` per turn)
          • **other sessions** — speaking/tutor still count as any-activity (their own goals live
            in those features); translator is excluded here since it's gated above.
        """
        rows = await self.s.execute(
            text(
                """
                SELECT d FROM (
                    SELECT (reviewed_at AT TIME ZONE :tz)::date AS d, count(*) AS n
                      FROM review_logs WHERE user_id = :uid GROUP BY d
                ) r WHERE r.n >= :round
                UNION
                SELECT DISTINCT (completed_at AT TIME ZONE :tz)::date AS d
                  FROM study_sessions
                 WHERE user_id = :uid AND kind = 'lesson' AND completed_at IS NOT NULL
                UNION
                SELECT d FROM (
                    SELECT (created_at AT TIME ZONE :tz)::date AS d, count(*) AS n
                      FROM usage_events
                     WHERE user_id = :uid AND operation = 'translator' GROUP BY d
                ) t WHERE t.n >= :tturns
                UNION
                SELECT DISTINCT (started_at AT TIME ZONE :tz)::date AS d
                  FROM sessions WHERE user_id = :uid AND mode <> 'translator'
                ORDER BY d DESC
                """
            ),
            {"uid": uid, "tz": tz_name, "round": kanji_round, "tturns": translator_min_turns},
        )
        return [r[0] for r in rows.all()]

    async def reviews_on(self, uid: uuid.UUID, day: date, tz_name: str) -> int:
        """Count of card reviews the user logged on the given LOCAL day (the daily-goal numerator)."""
        n = await self.s.scalar(
            text(
                """
                SELECT count(*) FROM review_logs
                 WHERE user_id = :uid AND (reviewed_at AT TIME ZONE :tz)::date = :day
                """
            ),
            {"uid": uid, "tz": tz_name, "day": day},
        )
        return int(n or 0)

    async def total_xp(self, uid: uuid.UUID) -> int:
        """Lifetime XP from SRS reviews + correct lesson attempts (doc 25 / doc 33 dashboard)."""
        review = await self.s.scalar(
            text(
                """
                SELECT coalesce(sum(
                  CASE rating WHEN 1 THEN 0 WHEN 2 THEN 5 ELSE 10 END
                ), 0)::int
                  FROM review_logs WHERE user_id = :uid
                """
            ),
            {"uid": uid},
        )
        lesson = await self.s.scalar(
            text(
                """
                SELECT coalesce(count(*) * 10, 0)::int
                  FROM exercise_attempts
                 WHERE user_id = :uid AND correct = true
                """
            ),
            {"uid": uid},
        )
        return int(review or 0) + int(lesson or 0)

    async def xp_on(self, uid: uuid.UUID, day: date, tz_name: str) -> int:
        """XP earned on one local calendar day."""
        review = await self.s.scalar(
            text(
                """
                SELECT coalesce(sum(
                  CASE rating WHEN 1 THEN 0 WHEN 2 THEN 5 ELSE 10 END
                ), 0)::int
                  FROM review_logs
                 WHERE user_id = :uid
                   AND (reviewed_at AT TIME ZONE :tz)::date = :day
                """
            ),
            {"uid": uid, "tz": tz_name, "day": day},
        )
        lesson = await self.s.scalar(
            text(
                """
                SELECT coalesce(count(*) * 10, 0)::int
                  FROM exercise_attempts
                 WHERE user_id = :uid AND correct = true
                   AND (created_at AT TIME ZONE :tz)::date = :day
                """
            ),
            {"uid": uid, "tz": tz_name, "day": day},
        )
        return int(review or 0) + int(lesson or 0)

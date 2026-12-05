"""Data access for the exercise bank (doc 38): chapters, exercises, generation runs, and the
learner-facing delivery layer (doc 42): attempts, lesson progress, frozen lesson sessions,
feedback, explain-cache, audio assets."""
import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import Text, cast, exists, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import uuid7
from app.models import (
    AudioAsset,
    Chapter,
    Exercise,
    ExerciseAttempt,
    ExerciseFeedback,
    ExerciseRevision,
    GenerationRun,
    LessonProgress,
    StudySession,
)
from app.models.user import User


class LearningRepo:
    def __init__(self, session: AsyncSession):
        self.s = session

    # ── chapters ──────────────────────────────────────────────────────────
    async def get_chapter(self, chapter_id: uuid.UUID) -> Chapter | None:
        return await self.s.get(Chapter, chapter_id)

    async def chapter_by_level_no(self, level: str, chapter_no: int) -> Chapter | None:
        return await self.s.scalar(
            select(Chapter).where(Chapter.level == level, Chapter.chapter_no == chapter_no)
        )

    async def list_chapters(self) -> list[Chapter]:
        q = select(Chapter).order_by(Chapter.order_index, Chapter.chapter_no)
        return list((await self.s.scalars(q)).all())

    async def active_exercise_counts(self) -> dict[uuid.UUID, int]:
        rows = await self.s.execute(
            select(Exercise.chapter_id, func.count())
            .where(Exercise.status == "active")
            .group_by(Exercise.chapter_id)
        )
        return {cid: int(n) for cid, n in rows.all()}

    async def set_chapter_status(self, chapter_id: uuid.UUID, status: str) -> Chapter | None:
        """Transition a chapter's publish status (draft ⇄ published). Returns None if missing."""
        ch = await self.s.get(Chapter, chapter_id)
        if ch is None:
            return None
        ch.status = status
        await self.s.flush()
        return ch

    async def create_chapter(
        self, *, level: str, chapter_no: int, title_id: str | None,
        title_en: str | None, order_index: int,
    ) -> Chapter:
        ch = Chapter(
            id=uuid7(), level=level, chapter_no=chapter_no, title_id=title_id,
            title_en=title_en, order_index=order_index, status="draft",
        )
        self.s.add(ch)
        await self.s.flush()
        return ch

    # ── exercises ─────────────────────────────────────────────────────────
    async def active_exercises(self, chapter_id: uuid.UUID) -> list[Exercise]:
        q = (
            select(Exercise)
            .where(Exercise.chapter_id == chapter_id, Exercise.status == "active")
            .order_by(Exercise.position, Exercise.id)
        )
        return list((await self.s.scalars(q)).all())

    async def add_exercise(self, ex: Exercise) -> Exercise:
        if ex.id is None:
            ex.id = uuid7()
        self.s.add(ex)
        await self.s.flush()
        return ex

    async def get_exercise(self, exercise_id: uuid.UUID) -> Exercise | None:
        return await self.s.get(Exercise, exercise_id)

    async def exercises_by_chapter(
        self, chapter_id: uuid.UUID, *, status: str | None = "active"
    ) -> list[Exercise]:
        q = select(Exercise).where(Exercise.chapter_id == chapter_id)
        if status:
            q = q.where(Exercise.status == status)
        return list((await self.s.scalars(q.order_by(Exercise.position, Exercise.id))).all())

    async def exercises_page(
        self, chapter_id: uuid.UUID, *, status: str | None = "active",
        q: str | None = None, limit: int = 20, offset: int = 0,
    ) -> tuple[list[Exercise], int]:
        base = select(Exercise).where(Exercise.chapter_id == chapter_id)
        if status:
            base = base.where(Exercise.status == status)
        if q:
            base = base.where(cast(Exercise.content, Text).ilike(f"%{q}%"))
        total = await self.s.scalar(select(func.count()).select_from(base.subquery())) or 0
        rows = list(
            (await self.s.scalars(
                base.order_by(Exercise.position, Exercise.id).limit(limit).offset(offset)
            )).all()
        )
        return rows, int(total)

    async def runs_by_chapter(self, chapter_id: uuid.UUID) -> list[GenerationRun]:
        q = (
            select(GenerationRun)
            .where(GenerationRun.chapter_id == chapter_id)
            .order_by(GenerationRun.created_at.desc())
        )
        return list((await self.s.scalars(q)).all())

    async def revisions_by_exercise(self, exercise_id: uuid.UUID) -> list[ExerciseRevision]:
        q = (
            select(ExerciseRevision)
            .where(ExerciseRevision.exercise_id == exercise_id)
            .order_by(ExerciseRevision.created_at.desc())
        )
        return list((await self.s.scalars(q)).all())

    # ── revisions (approve/reject LLM improvements; doc 41) ─────────────────
    async def add_revision(self, rev: ExerciseRevision) -> ExerciseRevision:
        if rev.id is None:
            rev.id = uuid7()
        self.s.add(rev)
        await self.s.flush()
        return rev

    async def get_revision(self, revision_id: uuid.UUID) -> ExerciseRevision | None:
        return await self.s.get(ExerciseRevision, revision_id)

    async def archive_active(self, chapter_id: uuid.UUID) -> int:
        """Mark all active exercises of a chapter archived (rebuild/replace). Keeps edited rows."""
        res = await self.s.execute(
            update(Exercise)
            .where(
                Exercise.chapter_id == chapter_id,
                Exercise.status == "active",
                Exercise.edited.is_(False),
            )
            .values(status="archived")
        )
        return int(getattr(res, "rowcount", 0) or 0)

    async def archive_for_rebuild(self, chapter_id: uuid.UUID) -> int:
        """Archive bank items for rebuild (doc 39 §6, doc 41).

        - Any active/flagged exercise linked to ``exercise_feedback`` is archived (audit trail).
        - Other active/flagged non-edited items are archived as in ``archive_active``.
        - Edited items without feedback survive (manual wins).
        - Open reports (pending/validated) on archived exercises are marked resolved.
        """
        has_feedback = exists(
            select(ExerciseFeedback.id).where(
                ExerciseFeedback.exercise_id == Exercise.id,
            )
        )
        to_archive = (
            select(Exercise.id)
            .where(
                Exercise.chapter_id == chapter_id,
                Exercise.status.in_(("active", "flagged")),
                or_(has_feedback, Exercise.edited.is_(False)),
            )
        )
        await self.s.execute(
            update(ExerciseFeedback)
            .where(
                ExerciseFeedback.exercise_id.in_(to_archive),
                ExerciseFeedback.status.in_(("pending", "validated")),
            )
            .values(status="resolved", resolution="superseded by rebuild")
        )
        res = await self.s.execute(
            update(Exercise)
            .where(
                Exercise.chapter_id == chapter_id,
                Exercise.status.in_(("active", "flagged")),
                or_(has_feedback, Exercise.edited.is_(False)),
            )
            .values(status="archived")
        )
        return int(getattr(res, "rowcount", 0) or 0)

    # ── generation runs ───────────────────────────────────────────────────
    async def create_run(
        self, *, chapter_id: uuid.UUID, params: dict[str, Any],
        requested_by: uuid.UUID | None, model: str | None,
    ) -> GenerationRun:
        run = GenerationRun(
            id=uuid7(), chapter_id=chapter_id, params=params,
            requested_by=requested_by, model=model, status="running",
        )
        self.s.add(run)
        await self.s.flush()
        return run

    async def finalize_run(
        self, run: GenerationRun, *, status: str,
        totals: dict[str, Any] | None = None, error: str | None = None,
    ) -> None:
        run.status = status
        run.totals = totals
        run.error = error
        run.finished_at = datetime.now(UTC)
        await self.s.flush()

    async def get_run(self, run_id: uuid.UUID) -> GenerationRun | None:
        return await self.s.get(GenerationRun, run_id)

    # ── delivery: path + progress (doc 42) ─────────────────────────────────
    async def published_chapters(self) -> list[Chapter]:
        q = (
            select(Chapter)
            .where(Chapter.status == "published")
            .order_by(Chapter.order_index, Chapter.chapter_no)
        )
        return list((await self.s.scalars(q)).all())

    async def exercises_by_ids(self, ids: list[uuid.UUID]) -> dict[uuid.UUID, Exercise]:
        if not ids:
            return {}
        rows = (await self.s.scalars(select(Exercise).where(Exercise.id.in_(ids)))).all()
        return {ex.id: ex for ex in rows}

    async def distinct_correct_count(self, user_id: uuid.UUID, chapter_id: uuid.UUID) -> int:
        """Distinct exercises in a chapter the user has answered correctly at least once."""
        q = (
            select(func.count(func.distinct(ExerciseAttempt.exercise_id)))
            .join(Exercise, Exercise.id == ExerciseAttempt.exercise_id)
            .where(
                ExerciseAttempt.user_id == user_id,
                ExerciseAttempt.correct.is_(True),
                Exercise.chapter_id == chapter_id,
                Exercise.status == "active",
            )
        )
        return int((await self.s.scalar(q)) or 0)

    # ── lesson_progress (the unlock gate + achievement) ────────────────────
    async def lesson_progress_for_chapter(
        self, user_id: uuid.UUID, chapter_id: uuid.UUID
    ) -> list[LessonProgress]:
        q = select(LessonProgress).where(
            LessonProgress.user_id == user_id, LessonProgress.chapter_id == chapter_id
        )
        return list((await self.s.scalars(q)).all())

    async def get_lesson_progress(
        self, user_id: uuid.UUID, chapter_id: uuid.UUID, part_index: int
    ) -> LessonProgress | None:
        q = select(LessonProgress).where(
            LessonProgress.user_id == user_id,
            LessonProgress.chapter_id == chapter_id,
            LessonProgress.part_index == part_index,
        )
        return await self.s.scalar(q)

    async def upsert_lesson_progress(
        self, user_id: uuid.UUID, chapter_id: uuid.UUID, part_index: int, *,
        status: str, total: int, accuracy: float, perfect: bool, stars: int,
    ) -> LessonProgress:
        """Record a completed part: keep the BEST accuracy/perfect/stars, bump attempts, set done."""
        row = await self.get_lesson_progress(user_id, chapter_id, part_index)
        now = datetime.now(UTC)
        if row is None:
            row = LessonProgress(
                id=uuid7(), user_id=user_id, chapter_id=chapter_id, part_index=part_index,
                status=status, total=total, best_accuracy=accuracy, perfect=perfect,
                stars=stars, attempts=1, completed_at=now if status == "done" else None,
            )
            self.s.add(row)
        else:
            row.status = status if status == "done" else row.status
            row.total = total
            row.best_accuracy = max(float(row.best_accuracy or 0), accuracy)
            row.perfect = bool(row.perfect) or perfect
            row.stars = max(int(row.stars or 0), stars)
            row.attempts = int(row.attempts or 0) + 1
            if status == "done" and row.completed_at is None:
                row.completed_at = now
        await self.s.flush()
        return row

    # ── frozen lesson sessions (reuse study_sessions, kind='lesson') ───────
    async def get_study_session(self, session_id: uuid.UUID) -> StudySession | None:
        return await self.s.get(StudySession, session_id)

    async def active_lesson_session(
        self, user_id: uuid.UUID, chapter_id: uuid.UUID, part_index: int
    ) -> StudySession | None:
        q = (
            select(StudySession)
            .where(
                StudySession.user_id == user_id,
                StudySession.kind == "lesson",
                StudySession.chapter_id == chapter_id,
                StudySession.part_index == part_index,
                StudySession.completed_at.is_(None),
            )
            .order_by(StudySession.created_at.desc())
            .limit(1)
        )
        return await self.s.scalar(q)

    async def create_lesson_session(
        self, user_id: uuid.UUID, *, chapter_id: uuid.UUID, part_index: int,
        exercise_ids: list[uuid.UUID], local_day: date,
    ) -> StudySession:
        sess = StudySession(
            id=uuid7(), user_id=user_id, kind="lesson", chapter_id=chapter_id,
            part_index=part_index, card_ids=[str(i) for i in exercise_ids], local_day=local_day,
        )
        self.s.add(sess)
        await self.s.flush()
        return sess

    async def complete_study_session(self, sess: StudySession) -> None:
        sess.completed_at = datetime.now(UTC)
        await self.s.flush()

    async def abandon_lesson_sessions(self, chapter_id: uuid.UUID) -> int:
        """Close in-flight lesson sessions after the bank is rebuilt so learners resume on active rows."""
        res = await self.s.execute(
            update(StudySession)
            .where(
                StudySession.chapter_id == chapter_id,
                StudySession.kind == "lesson",
                StudySession.completed_at.is_(None),
            )
            .values(completed_at=datetime.now(UTC))
        )
        return int(getattr(res, "rowcount", 0) or 0)

    async def count_session_answers(
        self, user_id: uuid.UUID, exercise_ids: list[uuid.UUID], since: datetime
    ) -> int:
        """Distinct frozen exercises answered since the session began — resume cursor + completion."""
        if not exercise_ids:
            return 0
        q = select(func.count(func.distinct(ExerciseAttempt.exercise_id))).where(
            ExerciseAttempt.user_id == user_id,
            ExerciseAttempt.exercise_id.in_(exercise_ids),
            ExerciseAttempt.created_at >= since,
        )
        return int((await self.s.scalar(q)) or 0)

    async def session_attempts(
        self, user_id: uuid.UUID, exercise_ids: list[uuid.UUID], since: datetime
    ) -> list[tuple[uuid.UUID, bool]]:
        """(exercise_id, correct) for every attempt in the frozen set since the run began, oldest
        first — used to compute combo, accuracy and the perfect (zero-mistake) flag."""
        if not exercise_ids:
            return []
        q = (
            select(ExerciseAttempt.exercise_id, ExerciseAttempt.correct)
            .where(
                ExerciseAttempt.user_id == user_id,
                ExerciseAttempt.exercise_id.in_(exercise_ids),
                ExerciseAttempt.created_at >= since,
            )
            .order_by(ExerciseAttempt.created_at)
        )
        return [(eid, bool(c)) for eid, c in (await self.s.execute(q)).all()]

    async def add_attempt(self, attempt: ExerciseAttempt) -> ExerciseAttempt:
        if attempt.id is None:
            attempt.id = uuid7()
        self.s.add(attempt)
        await self.s.flush()
        return attempt

    # ── feedback (queued pending; never mutates content) ───────────────────
    async def upsert_feedback(
        self, user_id: uuid.UUID, exercise_id: uuid.UUID, *,
        vote: str, reason: str | None, comment: str | None, lang: str,
    ) -> ExerciseFeedback:
        existing = await self.s.scalar(
            select(ExerciseFeedback).where(
                ExerciseFeedback.user_id == user_id,
                ExerciseFeedback.exercise_id == exercise_id,
            )
        )
        status = "pending" if vote == "down" else "resolved"
        if existing is None:
            existing = ExerciseFeedback(
                id=uuid7(), user_id=user_id, exercise_id=exercise_id, vote=vote,
                reason=reason, comment=comment, lang=lang, status=status,
            )
            self.s.add(existing)
        else:
            existing.vote = vote
            existing.reason = reason
            existing.comment = comment
            existing.lang = lang
            existing.status = status
        await self.s.flush()
        return existing

    async def get_feedback(self, feedback_id: uuid.UUID) -> ExerciseFeedback | None:
        return await self.s.get(ExerciseFeedback, feedback_id)

    async def list_feedback(
        self, *,
        status: str | None = "pending",
        chapter_id: uuid.UUID | None = None,
        reason: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[tuple[ExerciseFeedback, Exercise, Chapter, User | None]], int]:
        base = (
            select(ExerciseFeedback, Exercise, Chapter, User)
            .join(Exercise, Exercise.id == ExerciseFeedback.exercise_id)
            .join(Chapter, Chapter.id == Exercise.chapter_id)
            .join(User, User.id == ExerciseFeedback.user_id, isouter=True)
        )
        if status:
            base = base.where(ExerciseFeedback.status == status)
            # Actionable queues: only reports on the live bank (not superseded archived rows).
            if status in ("pending", "validated"):
                base = base.where(Exercise.status.in_(("active", "flagged")))
        if chapter_id:
            base = base.where(Exercise.chapter_id == chapter_id)
        if reason:
            base = base.where(ExerciseFeedback.reason == reason)
        total = await self.s.scalar(select(func.count()).select_from(base.subquery())) or 0
        rows = list(
            (await self.s.execute(
                base.order_by(ExerciseFeedback.created_at.desc()).limit(limit).offset(offset)
            )).all()
        )
        out: list[tuple[ExerciseFeedback, Exercise, Chapter, User | None]] = [
            (fb, ex, ch, usr) for fb, ex, ch, usr in rows
        ]
        return out, int(total)

    async def validate_feedback(
        self, feedback_id: uuid.UUID, *, valid: bool, admin_id: uuid.UUID, note: str | None,
    ) -> ExerciseFeedback | None:
        row = await self.s.get(ExerciseFeedback, feedback_id)
        if row is None:
            return None
        now = datetime.now(UTC)
        row.status = "validated" if valid else "rejected"
        row.validated_by = admin_id
        row.validated_at = now
        row.resolution = note
        if valid:
            ex = await self.get_exercise(row.exercise_id)
            if ex is not None:
                ex.status = "flagged"
        await self.s.flush()
        return row

    async def resolve_open_feedback(self, exercise_id: uuid.UUID) -> int:
        """Mark pending/validated reports resolved once a fix ships (doc 41 §1)."""
        rows = list(
            (await self.s.execute(
                select(ExerciseFeedback).where(
                    ExerciseFeedback.exercise_id == exercise_id,
                    ExerciseFeedback.status.in_(("pending", "validated")),
                )
            )).scalars()
        )
        for row in rows:
            row.status = "resolved"
        await self.s.flush()
        return len(rows)

    async def resolve_feedback_report(self, feedback_id: uuid.UUID) -> ExerciseFeedback | None:
        """Close a single open report (e.g. fix already applied outside this modal)."""
        row = await self.s.get(ExerciseFeedback, feedback_id)
        if row is None:
            return None
        if row.status not in ("pending", "validated"):
            return row
        row.status = "resolved"
        await self.s.flush()
        return row

    # ── audio assets ─────────────────────────────────────────────────────
    async def get_audio(self, asset_id: uuid.UUID) -> AudioAsset | None:
        return await self.s.get(AudioAsset, asset_id)

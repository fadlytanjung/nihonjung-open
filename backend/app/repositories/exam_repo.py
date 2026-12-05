"""Exam practice persistence (spec 005). The bank reads shared content only; sessions and answers
are per learner and always filtered by `user_id`."""
import uuid

from sqlalchemy import Select, delete, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Chapter, ExamAnswer, ExamSession, Exercise, Source, Vocab
from app.schemas.exam import ExerciseRow, VocabRow

EXAM_LEVEL = "N5"  # internal grounding metadata (constitution P12); never shown outside /exam
_EXERCISE_TYPES = ("mcq", "fill_blank", "build_sentence")


class ExamRepo:
    def __init__(self, session: AsyncSession):
        self.s = session

    async def bank_vocab(self) -> list[VocabRow]:
        """Vocab from shared N5 sources (ADR-009: shared content reads carry the visibility filter)."""
        stmt = (
            select(Vocab.id, Vocab.surface, Vocab.reading, Vocab.gloss_id, Vocab.gloss_en)
            .join(Source, Source.id == Vocab.source_id)
            .where(Source.jlpt == EXAM_LEVEL, Source.visibility == "shared")
            .order_by(Vocab.id)
        )
        return [
            VocabRow(id=r[0], surface=r[1], reading=r[2], gloss_id=r[3], gloss_en=r[4])
            for r in (await self.s.execute(stmt)).all()
        ]

    async def bank_exercises(self) -> list[ExerciseRow]:
        """Active exercises of published N5 chapters that map onto an exam mondai."""
        stmt = (
            select(Exercise.id, Exercise.type, Exercise.skill, Exercise.content, Exercise.grading, Exercise.explanation_en)
            .join(Chapter, Chapter.id == Exercise.chapter_id)
            .where(
                Chapter.level == EXAM_LEVEL,
                Chapter.status == "published",
                Exercise.status == "active",
                Exercise.type.in_(_EXERCISE_TYPES),
            )
            .order_by(Exercise.id)
        )
        return [
            ExerciseRow(id=r[0], type=r[1], skill=r[2], content=dict(r[3] or {}), grading=dict(r[4] or {}),
                        explanation_en=r[5])
            for r in (await self.s.execute(stmt)).all()
        ]


class ExamSessionRepo:
    """Sessions and answers. Every read is scoped by the learner's id (a foreign id is not found)."""

    def __init__(self, session: AsyncSession):
        self.s = session

    async def add_session(self, rec: ExamSession) -> None:
        self.s.add(rec)
        await self.s.flush()

    async def save_session(self, rec: ExamSession) -> None:
        """Write the record's changes now (the app's sessions do not autoflush), so later reads in
        the same request see the new status."""
        await self.s.flush()

    async def get_session(self, user_id: uuid.UUID, session_id: uuid.UUID) -> ExamSession | None:
        stmt = select(ExamSession).where(ExamSession.id == session_id, ExamSession.user_id == user_id)
        return (await self.s.execute(stmt)).scalar_one_or_none()

    async def list_sessions(self, user_id: uuid.UUID, limit: int) -> list[ExamSession]:
        stmt = (
            select(ExamSession).where(ExamSession.user_id == user_id)
            .order_by(ExamSession.created_at.desc()).limit(limit)
        )
        return list((await self.s.execute(stmt)).scalars())

    async def sessions_by_ids(self, user_id: uuid.UUID, ids: list[uuid.UUID]) -> list[ExamSession]:
        if not ids:
            return []
        stmt = select(ExamSession).where(ExamSession.user_id == user_id, ExamSession.id.in_(ids))
        return list((await self.s.execute(stmt)).scalars())

    async def session_answers(self, session_id: uuid.UUID) -> list[ExamAnswer]:
        stmt = select(ExamAnswer).where(ExamAnswer.session_id == session_id)
        return list((await self.s.execute(stmt)).scalars())

    async def put_answer(self, a: ExamAnswer) -> None:
        values = {
            "id": a.id, "session_id": a.session_id, "user_id": a.user_id, "item_index": a.item_index,
            "item_id": a.item_id, "mondai": a.mondai, "mode": a.mode, "choice": a.choice,
            "correct": a.correct, "answered_at": a.answered_at,
        }
        stmt = pg_insert(ExamAnswer).values(**values).on_conflict_do_update(
            constraint="uq_exam_answers_session_item",
            set_={"choice": a.choice, "correct": a.correct, "answered_at": a.answered_at},
        )
        await self.s.execute(stmt)

    async def delete_answer(self, session_id: uuid.UUID, item_index: int) -> None:
        await self.s.execute(
            delete(ExamAnswer).where(ExamAnswer.session_id == session_id, ExamAnswer.item_index == item_index)
        )

    def _graded(self, user_id: uuid.UUID) -> Select[tuple[ExamAnswer]]:
        """Answers that count: practice ones at once, simulation ones after submit."""
        return (
            select(ExamAnswer).join(ExamSession, ExamSession.id == ExamAnswer.session_id)
            .where(ExamAnswer.user_id == user_id, ExamSession.user_id == user_id,
                   or_(ExamSession.mode == "practice", ExamSession.status == "submitted"))
        )

    async def graded_answers(self, user_id: uuid.UUID, limit: int) -> list[ExamAnswer]:
        stmt = self._graded(user_id).order_by(ExamAnswer.answered_at.desc()).limit(limit)
        return list((await self.s.execute(stmt)).scalars())

    async def latest_per_item(self, user_id: uuid.UUID) -> list[ExamAnswer]:
        stmt = (
            self._graded(user_id).distinct(ExamAnswer.item_id)
            .order_by(ExamAnswer.item_id, ExamAnswer.answered_at.desc())
        )
        return list((await self.s.execute(stmt)).scalars())

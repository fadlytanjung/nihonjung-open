"""LearningRepo.archive_for_rebuild — preserves feedback-linked rows (doc 39/41)."""
import os
import uuid

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.db.session import dispose_engine, init_engine, session_scope
from app.models.learning import Exercise, ExerciseFeedback
from app.models.user import User
from app.repositories.learning_repo import LearningRepo


def _database_configured() -> bool:
    if os.getenv("DATABASE_URL"):
        return True
    return bool(get_settings().database_url)


pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not _database_configured(),
        reason="needs DATABASE_URL (local .env)",
    ),
]


@pytest.fixture
async def db():
    init_engine()
    yield
    await dispose_engine()


async def test_archive_for_rebuild_preserves_feedback_linked_rows(db):
    """Feedback-linked exercises are archived (not deleted); edited-only items survive."""
    chapter_id: uuid.UUID | None = None
    user_id: uuid.UUID | None = None
    flagged_id: uuid.UUID | None = None
    edited_id: uuid.UUID | None = None
    plain_id: uuid.UUID | None = None

    try:
        async with session_scope() as session:
            repo = LearningRepo(session)
            user_id = uuid.uuid4()
            session.add(User(id=user_id, email=f"rebuild-{user_id}@test.local"))
            ch = await repo.create_chapter(
                level="N5", chapter_no=900_001, title_id="Rebuild test",
                title_en=None, order_index=900_001,
            )
            chapter_id = ch.id

            flagged = Exercise(
                chapter_id=chapter_id, type="mcq", skill="vocab", difficulty=2, position=0,
                content={"sentence_id": "A ____", "options": [{"id": "x"}]},
                grading={"answer": 0}, fingerprint="fp-flagged", status="flagged",
            )
            edited = Exercise(
                chapter_id=chapter_id, type="mcq", skill="vocab", difficulty=2, position=1,
                content={"sentence_id": "B ____", "options": [{"id": "y"}]},
                grading={"answer": 0}, fingerprint="fp-edited", edited=True,
            )
            plain = Exercise(
                chapter_id=chapter_id, type="mcq", skill="vocab", difficulty=2, position=2,
                content={"sentence_id": "C ____", "options": [{"id": "z"}]},
                grading={"answer": 0}, fingerprint="fp-plain",
            )
            for ex in (flagged, edited, plain):
                await repo.add_exercise(ex)
            flagged_id, edited_id, plain_id = flagged.id, edited.id, plain.id

            session.add(ExerciseFeedback(
                user_id=user_id,
                exercise_id=flagged_id, vote="down", reason="wrong_answer", status="validated",
            ))
            await session.commit()

        async with session_scope() as session:
            repo = LearningRepo(session)
            n = await repo.archive_for_rebuild(chapter_id)
            await session.commit()
            assert n == 2  # flagged (feedback) + plain (non-edited active)

            flagged_ex = await repo.get_exercise(flagged_id)
            edited_ex = await repo.get_exercise(edited_id)
            plain_ex = await repo.get_exercise(plain_id)
            assert flagged_ex is not None and flagged_ex.status == "archived"
            assert plain_ex is not None and plain_ex.status == "archived"
            assert edited_ex is not None and edited_ex.status == "active"

            fb = (await session.execute(
                select(ExerciseFeedback).where(ExerciseFeedback.exercise_id == flagged_id)
            )).scalar_one()
            assert fb.status == "resolved"
            assert fb.resolution == "superseded by rebuild"
    finally:
        if chapter_id is not None:
            async with session_scope() as session:
                ch = await LearningRepo(session).get_chapter(chapter_id)
                if ch is not None:
                    await session.delete(ch)
                if user_id is not None:
                    u = await session.get(User, user_id)
                    if u is not None:
                        await session.delete(u)
                await session.commit()

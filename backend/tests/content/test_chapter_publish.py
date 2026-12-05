"""Service-level tests for the chapter draft → publish flow (doc 39/42).

The publish rule lives in `_resolve_publish`: a chapter is publishable only with ≥1 active
exercise. Exercised here with an in-memory fake repo (no DB), mirroring tests/content patterns.
"""
import uuid
from types import SimpleNamespace

import pytest

from app.core.errors import AppError
from app.routers.admin_content import _resolve_publish


class FakeLearningRepo:
    def __init__(self, chapter, exercise_count: int):
        self.chapter = chapter
        self.exercise_count = exercise_count

    async def get_chapter(self, chapter_id):
        return self.chapter if self.chapter and self.chapter.id == chapter_id else None

    async def active_exercise_counts(self):
        return {self.chapter.id: self.exercise_count} if self.exercise_count else {}

    async def set_chapter_status(self, chapter_id, status):
        if self.chapter and self.chapter.id == chapter_id:
            self.chapter.status = status
            return self.chapter
        return None


def _chapter(status: str = "draft"):
    return SimpleNamespace(
        id=uuid.uuid4(), level="N5", chapter_no=1, title_id="Bab 1",
        title_en=None, order_index=1, status=status,
    )


async def test_publish_with_no_exercises_is_rejected_422():
    ch = _chapter()
    repo = FakeLearningRepo(ch, exercise_count=0)
    with pytest.raises(AppError) as e:
        await _resolve_publish(repo, ch.id, publish=True)
    assert e.value.status == 422
    assert ch.status == "draft"  # unchanged


async def test_publish_with_exercises_sets_status_published():
    ch = _chapter()
    repo = FakeLearningRepo(ch, exercise_count=3)
    out, count = await _resolve_publish(repo, ch.id, publish=True)
    assert out.status == "published"
    assert count == 3


async def test_unpublish_returns_to_draft():
    ch = _chapter(status="published")
    repo = FakeLearningRepo(ch, exercise_count=3)
    out, _count = await _resolve_publish(repo, ch.id, publish=False)
    assert out.status == "draft"


async def test_unpublish_allowed_even_with_zero_exercises():
    ch = _chapter(status="published")
    repo = FakeLearningRepo(ch, exercise_count=0)
    out, _count = await _resolve_publish(repo, ch.id, publish=False)
    assert out.status == "draft"


async def test_publish_missing_chapter_404():
    repo = FakeLearningRepo(_chapter(), exercise_count=3)
    with pytest.raises(AppError) as e:
        await _resolve_publish(repo, uuid.uuid4(), publish=True)
    assert e.value.status == 404

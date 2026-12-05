"""Tests for chapter evidence backfill (legacy page refs → chunk ids)."""
import uuid
from types import SimpleNamespace

from app.services.evidence_backfill_service import _needs_backfill, backfill_chapter_evidence


def test_needs_backfill():
    uid = str(uuid.uuid4())
    assert _needs_backfill([uid]) is False
    assert _needs_backfill(["page-33"]) is True
    assert _needs_backfill([uid, "page-9"]) is True
    assert _needs_backfill([]) is False


class FakeLearningRepo:
    def __init__(self, chapter, exercises):
        self.chapter = chapter
        self.exercises = exercises

    async def exercises_by_chapter(self, chapter_id, *, status=None):
        return self.exercises if self.chapter.id == chapter_id else []


class FakeSourceRepo:
    def __init__(self, sources):
        self.sources = sources

    async def by_lesson(self, lesson):
        return self.sources


async def test_backfill_chapter_updates_legacy_refs(monkeypatch):
    ch_id = uuid.uuid4()
    chapter = SimpleNamespace(id=ch_id, chapter_no=3)
    sid = uuid.uuid4()
    chunk_id = str(uuid.uuid4())
    ex = SimpleNamespace(
        id=uuid.uuid4(),
        evidence_chunk_ids=["page-33"],
        page=33,
        source_id=None,
    )

    async def fake_backfill(refs, *, page, source_id, sources, scroll_pages=None):
        assert refs == ["page-33"]
        return [chunk_id], 33, sid

    monkeypatch.setattr(
        "app.services.evidence_backfill_service.backfill_exercise_evidence", fake_backfill,
    )

    result = await backfill_chapter_evidence(
        chapter,
        repo=FakeLearningRepo(chapter, [ex]),
        sources=FakeSourceRepo([
            SimpleNamespace(id=sid, page_start=27, page_end=37),
        ]),
    )
    assert result.scanned == 1
    assert result.updated == 1
    assert result.skipped == 0
    assert result.failed == 0
    assert ex.evidence_chunk_ids == [chunk_id]
    assert ex.source_id == sid
    assert ex.page == 33


async def test_backfill_chapter_skips_already_resolved():
    ch_id = uuid.uuid4()
    chapter = SimpleNamespace(id=ch_id, chapter_no=1)
    uid = str(uuid.uuid4())
    ex = SimpleNamespace(
        id=uuid.uuid4(),
        evidence_chunk_ids=[uid],
        page=10,
        source_id=uuid.uuid4(),
    )
    result = await backfill_chapter_evidence(
        chapter,
        repo=FakeLearningRepo(chapter, [ex]),
        sources=FakeSourceRepo([]),
    )
    assert result.scanned == 1
    assert result.updated == 0
    assert result.skipped == 1

"""Unit tests for admin feedback validation + evidence grounding (doc 41)."""
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

from app.models.learning import Chapter, Exercise, ExerciseFeedback
from app.repositories.learning_repo import LearningRepo
from app.services.evidence_service import (
    _chunk_rows_to_markdown,
    _dedupe_rows,
    _filter_by_chunk_index,
    _pages_from_evidence,
    _uuid_ids,
)


async def _aflush():
    return None


class FakeSession:
    def __init__(self, rows: dict):
        self._rows = rows

    async def get(self, model, key):
        if isinstance(key, tuple):
            return None
        return self._rows.get((model, key))

    async def scalar(self, _stmt):
        return len([k for k in self._rows if k[0] is ExerciseFeedback])

    async def execute(self, _stmt):
        fb_rows = [v for (m, _), v in self._rows.items() if m is ExerciseFeedback]
        ex_rows = [v for (m, _), v in self._rows.items() if m is Exercise]
        ch_rows = [v for (m, _), v in self._rows.items() if m is Chapter]
        user_rows = [v for (m, _), v in self._rows.items() if m.__name__ == "User"]
        out = []
        for fb in fb_rows:
            ex = next(e for e in ex_rows if e.id == fb.exercise_id)
            ch = next(c for c in ch_rows if c.id == ex.chapter_id)
            user = user_rows[0] if user_rows else None
            out.append((fb, ex, ch, user))
        return SimpleNamespace(all=lambda: out)

    async def flush(self):
        return None


def _feedback(*, status="pending", exercise_id=None):
    return ExerciseFeedback(
        id=uuid.uuid4(),
        exercise_id=exercise_id or uuid.uuid4(),
        user_id=uuid.uuid4(),
        vote="down",
        reason="wrong_answer",
        comment="jawaban seharusnya です",
        lang="id",
        status=status,
        created_at=datetime.now(UTC),
    )


def _exercise(chapter_id, *, status="active"):
    return Exercise(
        id=uuid.uuid4(), chapter_id=chapter_id, type="mcq", skill="vocab", difficulty=2,
        position=0, content={"sentence_id": "test"}, grading={"answer": 0},
        fingerprint="fp", evidence_chunk_ids=["chunk-1"], status=status, edited=False, version=1,
    )


async def test_validate_feedback_valid_flags_exercise():
    ch_id = uuid.uuid4()
    ex = _exercise(ch_id)
    fb = _feedback(exercise_id=ex.id)
    ch = Chapter(id=ch_id, level="N5", chapter_no=1, title_id="bab 1", title_en="Lesson 1", order_index=0, status="draft")
    from app.models.user import User
    user = User(id=fb.user_id, email="learner@test.com", google_sub="sub", role="learner")
    session = FakeSession({
        (ExerciseFeedback, fb.id): fb,
        (Exercise, ex.id): ex,
        (Chapter, ch_id): ch,
        (User, user.id): user,
    })
    admin_id = uuid.uuid4()
    repo = LearningRepo(session)
    out = await repo.validate_feedback(fb.id, valid=True, admin_id=admin_id, note="confirmed")
    assert out is not None
    assert out.status == "validated"
    assert out.validated_by == admin_id
    assert out.resolution == "confirmed"
    assert ex.status == "flagged"


async def test_validate_feedback_reject_does_not_flag():
    ch_id = uuid.uuid4()
    ex = _exercise(ch_id)
    fb = _feedback(exercise_id=ex.id)
    ch = Chapter(id=ch_id, level="N5", chapter_no=1, title_id="bab 1", title_en="Lesson 1", order_index=0, status="draft")
    session = FakeSession({
        (ExerciseFeedback, fb.id): fb,
        (Exercise, ex.id): ex,
        (Chapter, ch_id): ch,
    })
    repo = LearningRepo(session)
    out = await repo.validate_feedback(fb.id, valid=False, admin_id=uuid.uuid4(), note="false alarm")
    assert out.status == "rejected"
    assert ex.status == "active"


def test_chunk_rows_to_markdown_orders_and_formats():
    rows = [
        {"id": "b", "payload": {"page": 2, "section_path": ["B"], "md": "second"}},
        {"id": "a", "payload": {"page": 1, "section_path": ["A"], "md": "first"}},
    ]
    chunks, md = _chunk_rows_to_markdown(rows)
    assert [c.id for c in chunks] == ["a", "b"]
    assert "page 1" in md and "first" in md
    assert "page 2" in md and "second" in md


def test_pages_from_evidence_prefers_exercise_page():
    assert _pages_from_evidence(["page 12"], page=9) == [9, 12]


def test_pages_from_evidence_parses_page_dash_format():
    assert _pages_from_evidence(["page-33"], page=None) == [33]


def test_uuid_ids_skips_non_uuid_references():
    uid = str(uuid.uuid4())
    assert _uuid_ids(["page 9", uid, "block-x"]) == [uid]


def test_filter_by_chunk_index_narrows_page_rows():
    rows = [
        {"id": "a", "payload": {"chunk_index": 0, "md": "a"}},
        {"id": "b", "payload": {"chunk_index": 1, "md": "b"}},
    ]
    out = _filter_by_chunk_index(rows, {1})
    assert [r["id"] for r in out] == ["b"]


def test_dedupe_rows_by_id():
    rows = [{"id": "x", "payload": {}}, {"id": "x", "payload": {}}]
    assert len(_dedupe_rows(rows)) == 1

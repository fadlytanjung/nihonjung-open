"""Service tests for ContentGenerationService (doc 39) with injected fakes — no DB/LLM/vector store."""
import uuid
from types import SimpleNamespace

import pytest

from app.core.errors import AppError
from app.models import Chapter
from app.schemas.exercise import GeneratedExercise
from app.schemas.generation import GenerateParams
from app.services.content_generation_service import ContentGenerationService


class FakeLearningRepo:
    def __init__(self, chapter, existing=None, *, feedback_exercise_ids=None):
        self.chapter = chapter
        self.existing = list(existing or [])
        self.feedback_exercise_ids = set(feedback_exercise_ids or [])
        self.inserted: list = []
        self.archived = 0
        self.run = None

    async def get_chapter(self, cid):
        return self.chapter if self.chapter and self.chapter.id == cid else None

    async def create_run(self, *, chapter_id, params, requested_by, model):
        self.run = SimpleNamespace(
            id=uuid.uuid4(), chapter_id=chapter_id, params=params, requested_by=requested_by,
            model=model, status="running", totals=None, error=None,
            created_at=None, finished_at=None,
        )
        return self.run

    async def active_exercises(self, cid):
        return list(self.existing)

    async def archive_active(self, cid):
        n = len(self.existing)
        self.archived = n
        self.existing = []
        return n

    async def archive_for_rebuild(self, cid):
        kept = []
        n = 0
        for ex in self.existing:
            status = getattr(ex, "status", "active")
            if status not in ("active", "flagged"):
                kept.append(ex)
                continue
            has_fb = getattr(ex, "id", None) in self.feedback_exercise_ids
            edited = getattr(ex, "edited", False)
            if has_fb or not edited:
                ex.status = "archived"
                n += 1
            else:
                kept.append(ex)
        self.archived = n
        self.existing = kept
        return n

    async def abandon_lesson_sessions(self, cid):
        return 0

    async def add_exercise(self, ex):
        self.inserted.append(ex)
        return ex

    async def finalize_run(self, run, *, status, totals=None, error=None):
        run.status, run.totals, run.error = status, totals, error


def _mcq_item(stem, opts):
    # sentence-completion mcq: a Japanese stem with a blank + Japanese options (rule 5)
    return GeneratedExercise(
        type="mcq", skill="vocab", difficulty=2,
        content={"sentence_id": stem, "options": [{"id": o} for o in opts]},
        grading={"answer": 0}, explanation_id="alasan", evidence_chunk_ids=["c1"],
    )


def _existing_mcq(stem, opts):
    return SimpleNamespace(
        type="mcq", content={"sentence_id": stem, "options": [{"id": o} for o in opts]}
    )


def _chapter():
    return Chapter(id=uuid.uuid4(), level="N5", chapter_no=2, title_id="Bab 2",
                   order_index=2, status="draft")


async def _text(_chapter):
    return "CHAPTER MARKDOWN"


def _svc(repo, items):
    async def gen(_md, _params, _chapter_no=None):
        return items, (0, 0)
    return ContentGenerationService(repo, chapter_text=_text, generator=gen, model="test-model")


async def test_generate_inserts_valid_dedups_and_drops_invalid():
    ch = _chapter()
    repo = FakeLearningRepo(ch, existing=[_existing_mcq("わたしは 学生 ____ です。", ["です", "じゃ"])])
    items = [
        _mcq_item("わたしは 学生 ____ です。", ["じゃ", "です"]),   # exact dup of existing → skip
        _mcq_item("きょうは とても ____ です。", ["さむい", "あつい"]),  # new → insert
        _mcq_item("これは にほんご の ____ です。", ["ほん", "みず"]),   # new → insert
        GeneratedExercise(type="mcq", content={"options": [{"id": "x"}]}, grading={}),  # invalid
    ]
    out = await _svc(repo, items).generate(ch.id, GenerateParams(mode="topup"), requested_by=None)

    assert out.status == "done"
    assert out.totals["created"] == 2
    assert out.totals["dropped_invalid"] == 1
    assert out.totals["skipped_duplicate"] == 1
    assert out.totals["batch_action"] == "insert"
    assert len(repo.inserted) == 2
    # positions continue after existing; fingerprint set
    assert [e.position for e in repo.inserted] == [1, 2]
    assert all(e.fingerprint for e in repo.inserted)


async def test_generate_skip_all_when_whole_batch_duplicate_topup():
    ch = _chapter()
    existing = [
        _existing_mcq("わたしは 学生 ____ です。", ["です", "じゃ"]),
        _existing_mcq("きょうは ____ です。", ["さむい", "あつい"]),
    ]
    repo = FakeLearningRepo(ch, existing=existing)
    items = [  # same content re-generated (option order shuffled)
        _mcq_item("わたしは 学生 ____ です。", ["じゃ", "です"]),
        _mcq_item("きょうは ____ です。", ["あつい", "さむい"]),
    ]
    out = await _svc(repo, items).generate(ch.id, GenerateParams(mode="topup"), requested_by=None)

    assert out.totals["batch_action"] == "skip_all"
    assert out.totals["created"] == 0
    assert repo.inserted == [] and repo.archived == 0


async def test_generate_rebuild_archives_flagged_with_feedback():
    """Rebuild archives flagged/feedback-linked items instead of leaving them in the bank."""
    ch = _chapter()
    flagged = _existing_mcq("きょうは ____ です。", ["さむい", "あつい"])
    flagged.status = "flagged"
    flagged.id = uuid.uuid4()
    edited = _existing_mcq("これは ____ です。", ["ほん", "みず"])
    edited.status = "active"
    edited.edited = True
    edited.id = uuid.uuid4()
    repo = FakeLearningRepo(
        ch,
        existing=[flagged, edited],
        feedback_exercise_ids={flagged.id},
    )
    items = [_mcq_item("あしたは ____ です。", ["はれ", "あめ"])]
    out = await _svc(repo, items).generate(ch.id, GenerateParams(mode="rebuild"), requested_by=None)

    assert out.totals["batch_action"] == "replace_all"
    assert out.totals["archived"] == 1
    assert flagged.status == "archived"
    assert edited.status == "active"  # edited, no feedback — survives doc 39
    assert out.totals["created"] == 1
    assert len(repo.existing) == 1


async def test_generate_replace_all_when_duplicate_rebuild():
    ch = _chapter()
    existing = [
        _existing_mcq("わたしは 学生 ____ です。", ["です", "じゃ"]),
        _existing_mcq("きょうは ____ です。", ["さむい", "あつい"]),
    ]
    repo = FakeLearningRepo(ch, existing=existing)
    items = [
        _mcq_item("わたしは 学生 ____ です。", ["じゃ", "です"]),
        _mcq_item("きょうは ____ です。", ["あつい", "さむい"]),
    ]
    out = await _svc(repo, items).generate(ch.id, GenerateParams(mode="rebuild"), requested_by=None)

    assert out.totals["batch_action"] == "replace_all"
    assert out.totals["archived"] == 2
    assert out.totals["created"] == 2
    assert [e.position for e in repo.inserted] == [0, 1]   # fresh positions after archive


async def test_generate_chapter_not_found():
    repo = FakeLearningRepo(_chapter())
    with pytest.raises(AppError) as e:
        await _svc(repo, []).generate(uuid.uuid4(), GenerateParams(), requested_by=None)
    assert e.value.status == 404


def _mcq_with_evidence(stem, opts, evidence):
    return GeneratedExercise(
        type="mcq", skill="vocab", difficulty=2,
        content={"sentence_id": stem, "options": [{"id": o} for o in opts]},
        grading={"answer": 0}, explanation_id="alasan", evidence_chunk_ids=evidence,
    )


def _svc_with_sources(repo, items, sources):
    async def gen(_md, _params, _chapter_no=None):
        return items, (0, 0)

    async def chapter_sources(_chapter):
        return sources

    return ContentGenerationService(
        repo, chapter_text=_text, generator=gen, model="test-model", chapter_sources=chapter_sources,
    )


def _source(sid, *, page_start=None, page_end=None):
    return SimpleNamespace(id=sid, page_start=page_start, page_end=page_end)


async def test_generate_attributes_single_source_and_page():
    ch = _chapter()
    repo = FakeLearningRepo(ch)
    sid = uuid.uuid4()
    items = [
        _mcq_with_evidence("これは ____ です。", ["みず", "ほん"], ["page 9"]),
        _mcq_with_evidence("それは ____ です。", ["ひ", "き"], ["block-x"]),   # no page marker
    ]
    await _svc_with_sources(repo, items, [_source(sid, page_start=3, page_end=15)]).generate(
        ch.id, GenerateParams(mode="topup"), requested_by=None)

    assert len(repo.inserted) == 2
    assert all(e.source_id == sid for e in repo.inserted)   # single source → attributed
    assert repo.inserted[0].page == 9 and repo.inserted[1].page is None


async def test_generate_multi_source_maps_page_to_slice(monkeypatch):
    ch = _chapter()
    repo = FakeLearningRepo(ch)
    s1, s2 = uuid.uuid4(), uuid.uuid4()
    chunk_id = str(uuid.uuid4())

    async def fake_resolve(refs, *, source_id=None, scroll_pages=None):
        assert source_id == s1
        return [chunk_id], 5

    monkeypatch.setattr(
        "app.services.content_generation_service.resolve_evidence_refs", fake_resolve,
    )
    items = [_mcq_with_evidence("これは ____ です。", ["みず", "ほん"], ["page 5"])]
    await _svc_with_sources(
        repo, items,
        [_source(s1, page_start=1, page_end=15), _source(s2, page_start=16, page_end=26)],
    ).generate(ch.id, GenerateParams(mode="topup"), requested_by=None)

    ex = repo.inserted[0]
    assert ex.source_id == s1
    assert ex.page == 5
    assert ex.evidence_chunk_ids == [chunk_id]


def test_missing_en_flags_pair_without_left_en():
    """When EN is requested, a match_pairs pair missing `left_en` is incomplete (would render as
    Indonesian to an EN learner) — the completeness gate must catch it so the item is dropped."""
    from app.services.content_generation_service import _missing_en

    incomplete = GeneratedExercise(
        type="match_pairs", skill="vocab",
        content={"pairs": [
            {"ja": "ほん", "left_id": "Buku", "left_en": "Book"},
            {"ja": "じしょ", "left_id": "Kamus"},  # no left_en
        ]},
        grading={},
    )
    assert any("left_en" in e for e in _missing_en(incomplete))

    complete = GeneratedExercise(
        type="match_pairs", skill="vocab",
        content={"pairs": [
            {"ja": "ほん", "left_id": "Buku", "left_en": "Book"},
            {"ja": "じしょ", "left_id": "Kamus", "left_en": "Dictionary"},
        ]},
        grading={},
    )
    assert _missing_en(complete) == []

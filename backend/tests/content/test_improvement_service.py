"""Service tests for the approve/reject improvement workflow (doc 41) — fakes, no DB/LLM."""
import uuid
from types import SimpleNamespace

import pytest

from app.core.errors import AppError
from app.models import Exercise
from app.schemas.improve import ProposedPatch
from app.services.improvement_service import ImprovementService


async def _aflush():
    return None


class FakeImproveRepo:
    def __init__(self, exercise):
        self.ex = exercise
        self.revisions: dict = {}
        self.resolved: list[uuid.UUID] = []
        self.s = SimpleNamespace(flush=_aflush)

    async def get_exercise(self, eid):
        return self.ex if self.ex and self.ex.id == eid else None

    async def add_revision(self, rev):
        rev.id = rev.id or uuid.uuid4()
        self.revisions[rev.id] = rev
        return rev

    async def get_revision(self, rid):
        return self.revisions.get(rid)

    async def resolve_open_feedback(self, eid):
        self.resolved.append(eid)
        return 1


def _exercise():
    return Exercise(
        id=uuid.uuid4(), chapter_id=uuid.uuid4(), type="mcq", skill="vocab", difficulty=2,
        position=0,
        content={"sentence_id": "わたしは 学生 ____ です。", "options": [{"id": "です"}, {"id": "じゃ"}]},
        grading={"answer": 0}, fingerprint="fp0", explanation_id="lama", explanation_romaji=None,
        evidence_chunk_ids=[], status="active", edited=False, version=1,
    )


def _svc(repo, patch):
    async def fake_llm(_item, _instruction, _regen, *, evidence_md=""):
        return patch, (0, 0)
    return ImprovementService(repo, improve_llm=fake_llm)


async def test_improve_rejects_archived_exercise():
    ex = _exercise()
    ex.status = "archived"
    repo = FakeImproveRepo(ex)
    patch = ProposedPatch(explanation_id="本 berarti buku")
    svc = _svc(repo, patch)
    with pytest.raises(AppError) as exc:
        await svc.propose(ex.id, instruction="fix", regenerate=["explanation"], requested_by=None)
    assert exc.value.status == 409


async def test_propose_active_exercise_without_feedback_flag():
    ex = _exercise()  # status active — admin chapter detail path
    repo = FakeImproveRepo(ex)
    patch = ProposedPatch(explanation_id="本 berarti buku", explanation_romaji="hon berarti buku")
    rev = await _svc(repo, patch).propose(
        ex.id, instruction="perbaiki penjelasan", regenerate=["explanation"], requested_by=None,
    )
    assert rev.status == "proposed" and rev.version == 2


async def test_propose_stores_pending_revision_without_changing_exercise():
    ex = _exercise()
    ex.status = "flagged"
    repo = FakeImproveRepo(ex)
    patch = ProposedPatch(explanation_id="本 berarti buku", explanation_romaji="hon berarti buku")
    rev = await _svc(repo, patch).propose(
        ex.id, instruction="perbaiki penjelasan", regenerate=["explanation"], requested_by=None
    )
    assert rev.status == "proposed" and rev.version == 2
    assert rev.snapshot["explanation_id"] == "本 berarti buku"
    assert ex.explanation_id == "lama" and ex.version == 1   # untouched until approved


async def test_approve_applies_new_version_and_protects():
    ex = _exercise()
    ex.status = "flagged"
    repo = FakeImproveRepo(ex)
    patch = ProposedPatch(explanation_id="本 berarti buku", explanation_romaji="hon berarti buku")
    svc = _svc(repo, patch)
    proposed = await svc.propose(ex.id, instruction="fix", regenerate=["explanation"], requested_by=None)

    out = await svc.approve(proposed.id)
    assert out.status == "applied"
    assert ex.explanation_id == "本 berarti buku"
    assert ex.version == 2 and ex.edited is True
    assert ex.status == "active"
    assert ex.fingerprint  # recomputed
    assert repo.resolved == [ex.id]
    # a history snapshot of the prior state was recorded
    assert any(r.status == "history" for r in repo.revisions.values())


async def test_reject_leaves_exercise_unchanged():
    ex = _exercise()
    ex.status = "flagged"
    repo = FakeImproveRepo(ex)
    svc = _svc(repo, ProposedPatch(explanation_id="x", explanation_romaji="x"))
    proposed = await svc.propose(ex.id, instruction="fix", regenerate=["explanation"], requested_by=None)

    out = await svc.reject(proposed.id, note="tidak perlu")
    assert out.status == "rejected" and out.note == "tidak perlu"
    assert ex.explanation_id == "lama" and ex.version == 1 and ex.edited is False


async def test_propose_invalid_patch_rejected_422():
    ex = _exercise()
    ex.status = "flagged"
    repo = FakeImproveRepo(ex)
    # patch breaks answer index while deep-merging keeps options
    svc = _svc(repo, ProposedPatch(grading={"answer": 9}))
    with pytest.raises(AppError) as e:
        await svc.propose(ex.id, instruction="break it", regenerate=["grading"], requested_by=None)
    assert e.value.status == 422


async def test_approve_non_proposed_conflicts():
    ex = _exercise()
    ex.status = "flagged"
    repo = FakeImproveRepo(ex)
    svc = _svc(repo, ProposedPatch(explanation_id="x", explanation_romaji="x"))
    proposed = await svc.propose(ex.id, instruction="fix", regenerate=["explanation"], requested_by=None)
    await svc.approve(proposed.id)
    with pytest.raises(AppError) as e:
        await svc.approve(proposed.id)   # second approve → already applied
    assert e.value.status == 409

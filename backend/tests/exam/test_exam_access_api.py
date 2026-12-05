"""The exam gate — spec 005, AC-005-1. Every `/exam/*` call by a learner without access is a
403 `exam_not_enabled`; admins always pass. Repo faked, no database."""
import uuid

import pytest

from app.core.errors import AppError
from app.repositories.exam_access_repo import ExamAccessRepo
from app.schemas.auth import CurrentUser
from app.services.exam_gate import ensure_exam_access


@pytest.fixture
def flag(monkeypatch):
    state = {"value": False, "reads": 0}

    async def fake_get(self, user_id):
        state["reads"] += 1
        return state["value"]

    monkeypatch.setattr(ExamAccessRepo, "get", fake_get)
    return state


def _user(role: str) -> CurrentUser:
    return CurrentUser(id=uuid.uuid4(), role=role, ui_lang="id")


async def test_ac005_1_learner_without_access_gets_403_exam_not_enabled(flag):
    with pytest.raises(AppError) as e:
        await ensure_exam_access(object(), _user("learner"))  # type: ignore[arg-type]
    assert e.value.status == 403 and e.value.code == "exam_not_enabled"


async def test_ac005_1_learner_with_access_passes(flag):
    flag["value"] = True
    await ensure_exam_access(object(), _user("learner"))  # type: ignore[arg-type]


async def test_ac005_2_admin_passes_without_reading_the_flag(flag):
    await ensure_exam_access(object(), _user("admin"))  # type: ignore[arg-type]
    assert flag["reads"] == 0

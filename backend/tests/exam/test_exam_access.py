"""Who may open exam practice — spec 005, AC-005-2. Pure rule + the tolerant repo read."""
import uuid
from contextlib import asynccontextmanager

import pytest
from sqlalchemy.exc import DBAPIError

from app.repositories.exam_access_repo import ExamAccessRepo
from app.services.exam_access import has_exam_access


@pytest.mark.parametrize(
    ("role", "flag", "want"),
    [
        ("admin", False, True),    # admins always have it
        ("admin", None, True),
        ("learner", True, True),
        ("learner", False, False),
        ("learner", None, False),  # unknown (no row, no column) → no access
    ],
)
def test_ac005_2_admin_always_has_exam_access_learners_only_when_enabled(role, flag, want):
    assert has_exam_access(role=role, flag=flag) is want


class _MissingColumnSession:
    """A session on a database that has not run the exam_access migration."""

    @asynccontextmanager
    async def begin_nested(self):
        yield

    async def execute(self, *_a, **_k):
        raise DBAPIError("SELECT quotas.exam_access", {}, Exception("column quotas.exam_access does not exist"))


async def test_ac005_2_missing_column_reads_as_no_access_instead_of_failing():
    repo = ExamAccessRepo(_MissingColumnSession())  # type: ignore[arg-type]
    assert await repo.get(uuid.uuid4()) is False
    assert await repo.migrated() is False

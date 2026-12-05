"""Tests for GET /admin/usage (doc 15 §2)."""
import uuid
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.core.errors import AppError
from app.repositories.usage_repo import UsageRepo
from app.services.admin_service import AdminService


class FakeSession:
    def __init__(self, *, scalar_results=None, execute_results=None):
        self._scalar = scalar_results or []
        self._execute = execute_results or []
        self._scalar_i = 0
        self._execute_i = 0

    async def scalar(self, _stmt):
        if self._scalar_i >= len(self._scalar):
            return 0
        v = self._scalar[self._scalar_i]
        self._scalar_i += 1
        return v

    async def execute(self, _stmt):
        if self._execute_i >= len(self._execute):
            return SimpleNamespace(all=lambda: [], one=lambda: (0, 0, 0, 0))
        v = self._execute[self._execute_i]
        self._execute_i += 1
        return v


@pytest.mark.asyncio
async def test_admin_usage_rejects_inverted_range():
    svc = AdminService(FakeSession(), SimpleNamespace(monthly_cost_ceiling_usd=200.0))
    with pytest.raises(AppError) as exc:
        await svc.usage_report(
            from_=date(2026, 6, 10),
            to=date(2026, 6, 1),
            user_id=None,
            q=None,
            limit=10,
            offset=0,
        )
    assert exc.value.status == 422


@pytest.mark.asyncio
async def test_admin_usage_page_maps_rows(monkeypatch):
    uid = uuid.uuid4()
    row = SimpleNamespace(
        user_id=uid,
        display_name="Budi",
        email="budi@example.com",
        audio_seconds=120,
        tokens_in=1000,
        tokens_out=200,
        est_cost_usd=Decimal("1.2345"),
    )
    session = FakeSession(
        scalar_results=[1],
        execute_results=[
            SimpleNamespace(all=lambda: [row]),
            SimpleNamespace(one=lambda: (120, 1000, 200, Decimal("1.2345"))),
        ],
    )
    repo = UsageRepo(session)
    items, total, totals = await repo.admin_usage_page(
        start=date(2026, 6, 1),
        end=date(2026, 6, 6),
        limit=10,
        offset=0,
    )
    assert total == 1
    assert items[0]["email"] == "budi@example.com"
    assert items[0]["est_cost_usd"] == pytest.approx(1.2345)
    assert totals["tokens_in"] == 1000

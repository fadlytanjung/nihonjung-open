"""Tests for evidence reference parsing + chunk-id resolution (doc 38/39/40)."""
import uuid
from types import SimpleNamespace

import pytest

from app.services.evidence_resolve import (
    chunk_indices_from_refs,
    parse_page_from_ref,
    pick_source_for_page,
    primary_page_from_refs,
    resolve_evidence_refs,
    uuid_refs,
)


@pytest.mark.parametrize("ref,page", [
    ("page 9", 9),
    ("page-33", 33),
    ("page_36", 36),
    ("PAGE33", 33),
    ("--- page 17 ---", 17),
    ("block-x", None),
    ("3", None),
])
def test_parse_page_from_ref(ref, page):
    assert parse_page_from_ref(ref) == page


def test_primary_page_from_refs():
    assert primary_page_from_refs(["block-x", "page-33"]) == 33


def test_chunk_indices_from_refs():
    assert chunk_indices_from_refs(["page 9", "3", "7"]) == {3, 7}


def test_uuid_refs():
    uid = str(uuid.uuid4())
    assert uuid_refs(["page 9", uid, "nope"]) == [uid]


def test_pick_source_for_page_single():
    sid = uuid.uuid4()
    src = SimpleNamespace(id=sid, page_start=3, page_end=15)
    assert pick_source_for_page([src], 9) == sid
    assert pick_source_for_page([src], None) == sid


def test_pick_source_for_page_multi_slice():
    s1 = SimpleNamespace(id=uuid.uuid4(), page_start=3, page_end=15)
    s2 = SimpleNamespace(id=uuid.uuid4(), page_start=16, page_end=26)
    s3 = SimpleNamespace(id=uuid.uuid4(), page_start=27, page_end=37)
    sources = [s1, s2, s3]
    assert pick_source_for_page(sources, 33) == s3.id
    assert pick_source_for_page(sources, 5) == s1.id
    assert pick_source_for_page(sources, None) is None


async def test_resolve_evidence_refs_scrolls_page():
    sid = uuid.uuid4()
    chunk_a = str(uuid.uuid4())
    chunk_b = str(uuid.uuid4())

    async def fake_scroll(source_id, pages):
        assert source_id == sid
        assert pages == [33]
        return [
            {"id": chunk_a, "payload": {"page": 33, "chunk_index": 0, "md": "a"}},
            {"id": chunk_b, "payload": {"page": 33, "chunk_index": 1, "md": "b"}},
        ]

    ids, page = await resolve_evidence_refs(
        ["page-33"], source_id=sid, scroll_pages=fake_scroll,
    )
    assert ids == [chunk_a, chunk_b]
    assert page == 33


async def test_resolve_evidence_refs_filters_chunk_index():
    sid = uuid.uuid4()
    uid_a = str(uuid.uuid4())
    uid_b = str(uuid.uuid4())

    async def fake_scroll(source_id, pages):
        return [
            {"id": uid_a, "payload": {"page": 5, "chunk_index": 0, "md": "a"}},
            {"id": uid_b, "payload": {"page": 5, "chunk_index": 2, "md": "b"}},
        ]

    ids, page = await resolve_evidence_refs(
        ["0", "page 5"], source_id=sid, scroll_pages=fake_scroll,
    )
    assert ids == [uid_a]
    assert page == 5


async def test_resolve_evidence_refs_no_source_keeps_refs():
    ids, page = await resolve_evidence_refs(["page-28"], source_id=None)
    assert ids == ["page-28"]
    assert page == 28

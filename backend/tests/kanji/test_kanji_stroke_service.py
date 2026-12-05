"""KanjiStrokeService — DB-first serve + lazy CDN cache (doc 45)."""
from types import SimpleNamespace

from app.services import kanji_stroke_service as svc_mod
from app.services.kanji_stroke_service import KanjiStrokeService

HW = {"strokes": ["M 0 0 L 10 0 Z"], "medians": [[[0, 0], [10, 0]]], "radStrokes": [0]}


class FakeRepo:
    def __init__(self, row=None):
        self.row = row
        self.upserts: list[tuple] = []

    async def get(self, char):
        return self.row

    async def upsert(self, char, data, *, source):
        self.upserts.append((char, data, source))
        self.row = SimpleNamespace(
            char=char,
            strokes=data["strokes"],
            medians=data["medians"],
            rad_strokes=data.get("radStrokes"),
            source=source,
        )


async def test_db_hit_serves_without_fetch(monkeypatch):
    called = False

    async def boom(_char):  # the provider must not be touched on a DB hit
        nonlocal called
        called = True
        return None

    monkeypatch.setattr(svc_mod.hanzi_writer, "fetch_stroke_data", boom)
    row = SimpleNamespace(
        char="南", strokes=HW["strokes"], medians=HW["medians"], rad_strokes=[0], source="kanjivg"
    )
    out, fetched = await KanjiStrokeService(FakeRepo(row)).get_or_fetch("南")
    assert called is False
    assert fetched is False
    assert out.char == "南"
    assert out.source == "kanjivg"
    assert out.rad_strokes == [0]


async def test_miss_fetches_and_caches(monkeypatch):
    async def fake(_char):
        return HW

    monkeypatch.setattr(svc_mod.hanzi_writer, "fetch_stroke_data", fake)
    repo = FakeRepo(None)
    out, fetched = await KanjiStrokeService(repo).get_or_fetch("画")
    assert fetched is True  # caller should commit
    assert repo.upserts and repo.upserts[0][2] == "hanzi-writer"
    assert out.source == "hanzi-writer"
    assert out.strokes == HW["strokes"]
    assert out.rad_strokes == [0]  # hanzi-writer's radStrokes mapped through


async def test_miss_and_cdn_none_returns_none(monkeypatch):
    async def fake(_char):
        return None

    monkeypatch.setattr(svc_mod.hanzi_writer, "fetch_stroke_data", fake)
    out, fetched = await KanjiStrokeService(FakeRepo(None)).get_or_fetch("々")
    assert out is None
    assert fetched is False

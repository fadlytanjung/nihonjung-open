"""Unit/service tests for upload-once + slice-into-chapters (doc 18 §7).

The original is stored in GCS as a `kind='original'` source (never raw bytes in Postgres); each
slice becomes a child `kind='material'` source (`parent_source_id`). GCS + the parser are stubbed.
"""
import io
import uuid
from types import SimpleNamespace

import pytest
from pypdf import PdfWriter

from app.core.errors import AppError
from app.jobs.pipeline.pdf import page_count
from app.schemas.staged import ProcessIn, SliceSpec
from app.services.staged_upload_service import StagedUploadService


def _pdf(n_pages: int) -> bytes:
    w = PdfWriter()
    for _ in range(n_pages):
        w.add_blank_page(width=200, height=200)
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


def test_page_count_pdf_and_non_pdf():
    assert page_count(_pdf(5)) == 5
    assert page_count(b"not a pdf") is None


class FakeSourceRepo:
    def __init__(self, original=None):
        self.added: list = []
        self.by_id: dict = {}
        self.originals: dict = {}
        if original is not None:
            self.by_id[original.id] = original

    async def original_by_hash(self, owner_id, file_hash):
        return self.originals.get((owner_id, file_hash))

    async def add(self, src):
        if getattr(src, "id", None) is None:
            src.id = uuid.uuid4()
        self.added.append(src)
        self.by_id[src.id] = src
        if src.kind == "original":
            self.originals[(src.owner_id, src.file_hash)] = src
        return src

    async def get(self, sid):
        return self.by_id.get(sid)


class FakeChapterRepo:
    def __init__(self):
        self.chapters: dict = {}
        self.created: list = []

    async def chapter_by_level_no(self, level, no):
        return self.chapters.get((level, no))

    async def create_chapter(self, *, level, chapter_no, title_id, title_en, order_index):
        ch = SimpleNamespace(
            id=uuid.uuid4(), level=level, chapter_no=chapter_no,
            title_id=title_id, title_en=title_en,
        )
        self.chapters[(level, chapter_no)] = ch
        self.created.append(ch)
        return ch


def _original():
    return SimpleNamespace(
        id=uuid.uuid4(), owner_id=uuid.uuid4(), file_name="MODUL.pdf",
        mime_type="application/pdf", kind="original", status="staged",
        gcs_path="gs://bucket/originals/2026_06_04/MODUL.pdf", page_count=40,
    )


def _svc(sources, chapters, *, should_ingest=True):
    calls, scheduled, stored, loaded = [], [], [], []

    async def prepare(**kw):
        calls.append(kw)
        return uuid.uuid4(), should_ingest

    def ingest(sid):
        scheduled.append(sid)

    async def store_original(data, file_name, mime):
        stored.append((file_name, mime, len(data)))
        return f"gs://bucket/originals/2026_06_04/{file_name}"

    async def load_original(src):
        loaded.append(src.id)
        return _pdf(40)

    svc = StagedUploadService(
        sources, chapters, prepare=prepare, ingest=ingest,
        store_original=store_original, load_original=load_original,
    )
    return svc, SimpleNamespace(calls=calls, scheduled=scheduled, stored=stored, loaded=loaded)


async def test_stage_stores_original_in_gcs_not_postgres():
    sources, chapters = FakeSourceRepo(), FakeChapterRepo()
    svc, spy = _svc(sources, chapters)

    out = await svc.stage(
        owner_id=uuid.uuid4(), file_name="MODUL.pdf", mime="application/pdf", data=_pdf(40),
    )

    assert out.status == "staged" and out.page_count == 40
    assert len(spy.stored) == 1                       # uploaded to GCS exactly once
    src = sources.added[0]
    assert src.kind == "original" and src.gcs_path
    assert not hasattr(src, "raw")                    # no raw bytes persisted in Postgres


async def test_stage_idempotent_same_bytes_no_reupload():
    sources, chapters = FakeSourceRepo(), FakeChapterRepo()
    svc, spy = _svc(sources, chapters)
    owner, data = uuid.uuid4(), _pdf(10)

    a = await svc.stage(owner_id=owner, file_name="m.pdf", mime="application/pdf", data=data)
    b = await svc.stage(owner_id=owner, file_name="m.pdf", mime="application/pdf", data=data)

    assert a.upload_id == b.upload_id
    assert len(spy.stored) == 1                       # second stage reused the existing original


async def test_process_slices_creates_chapters_and_ingests():
    original = _original()
    sources = FakeSourceRepo(original=original)
    svc, spy = _svc(sources, FakeChapterRepo())
    chapters = svc.chapters  # type: ignore[attr-defined]
    body = ProcessIn(slices=[
        SliceSpec(page_from=3, page_to=15, chapter_no=1, title_id="Bab 1"),
        SliceSpec(page_from=16, page_to=26, chapter_no=2, title_id="Bab 2"),
    ], level="N5")

    out = await svc.process(original.id, body, owner_id=original.owner_id)

    assert len(out.items) == 2
    assert all(i.chapter_id is not None for i in out.items)
    assert len(chapters.created) == 2 and len(spy.scheduled) == 2
    assert spy.loaded == [original.id]                # original fetched once from GCS
    # page ranges + chapter→lesson + parent link threaded into prepare
    assert spy.calls[0]["page_start"] == 3 and spy.calls[0]["page_end"] == 15
    assert spy.calls[0]["lesson"] == 1 and spy.calls[0]["parent_source_id"] == original.id
    assert spy.calls[1]["lesson"] == 2
    assert original.status == "done"


async def test_process_reference_ingests_whole_file_no_chapter():
    original = _original()
    svc, spy = _svc(FakeSourceRepo(original=original), FakeChapterRepo())
    chapters = svc.chapters  # type: ignore[attr-defined]

    out = await svc.process(original.id, ProcessIn(reference=True), owner_id=original.owner_id)

    assert len(out.items) == 1 and out.items[0].chapter_id is None
    assert spy.calls[0]["page_start"] is None and spy.calls[0]["lesson"] is None
    assert spy.calls[0]["parent_source_id"] == original.id
    assert len(chapters.created) == 0 and len(spy.scheduled) == 1


async def test_process_duplicate_skips_ingest():
    original = _original()
    svc, spy = _svc(FakeSourceRepo(original=original), FakeChapterRepo(), should_ingest=False)

    out = await svc.process(
        original.id, ProcessIn(slices=[SliceSpec(page_from=1, page_to=2, chapter_no=1)]),
        owner_id=original.owner_id,
    )
    assert out.items[0].status == "duplicate"
    assert spy.scheduled == []                         # nothing re-ingested


async def test_process_owner_mismatch_404():
    original = _original()
    svc, _spy = _svc(FakeSourceRepo(original=original), FakeChapterRepo())
    with pytest.raises(AppError) as e:
        await svc.process(original.id, ProcessIn(reference=True), owner_id=uuid.uuid4())
    assert e.value.status == 404


class FakeChapterRepoCapture(FakeChapterRepo):
    """Captures the title_en passed to create_chapter (verifies LLM autofill)."""

    async def create_chapter(self, *, level, chapter_no, title_id, title_en, order_index):
        ch = await super().create_chapter(
            level=level, chapter_no=chapter_no, title_id=title_id,
            title_en=title_en, order_index=order_index,
        )
        ch.title_en = title_en
        ch.title_id = title_id
        return ch


async def test_process_autofills_title_en_via_translate():
    original = _original()
    sources = FakeSourceRepo(original=original)
    chapters = FakeChapterRepoCapture()
    svc, _spy = _svc(sources, chapters)

    called: list[str] = []

    async def translate_title(title_id):
        called.append(title_id)
        return "Chapter X EN"

    svc._translate_title = translate_title  # type: ignore[attr-defined]
    body = ProcessIn(
        slices=[SliceSpec(page_from=3, page_to=15, chapter_no=1, title_id="Bab 1")], level="N5",
    )

    await svc.process(original.id, body, owner_id=original.owner_id)

    assert called == ["Bab 1"]
    assert chapters.created[0].title_en == "Chapter X EN"


async def test_process_explicit_title_en_used_verbatim_no_llm():
    original = _original()
    chapters = FakeChapterRepoCapture()
    svc, _spy = _svc(FakeSourceRepo(original=original), chapters)

    called: list[str] = []

    async def translate_title(title_id):
        called.append(title_id)
        return "should not be used"

    svc._translate_title = translate_title  # type: ignore[attr-defined]
    body = ProcessIn(slices=[SliceSpec(
        page_from=3, page_to=15, chapter_no=1, title_id="Bab 1", title_en="Manual EN",
    )], level="N5")

    await svc.process(original.id, body, owner_id=original.owner_id)

    assert called == []                                   # explicit title_en → LLM not called
    assert chapters.created[0].title_en == "Manual EN"


async def test_process_backfills_title_en_when_chapter_already_exists():
    original = _original()
    chapters = FakeChapterRepoCapture()
    existing = SimpleNamespace(
        id=uuid.uuid4(), level="N5", chapter_no=1,
        title_id="Introduction", title_en=None,
    )
    chapters.chapters[("N5", 1)] = existing
    svc, _spy = _svc(FakeSourceRepo(original=original), chapters)

    async def translate_title(title_id):
        return f"{title_id} (EN)"

    svc._translate_title = translate_title  # type: ignore[attr-defined]
    body = ProcessIn(
        slices=[SliceSpec(page_from=3, page_to=15, chapter_no=1, title_id="Introduction")],
        level="N5",
    )

    await svc.process(original.id, body, owner_id=original.owner_id)

    assert len(chapters.created) == 0
    assert existing.title_en == "Introduction (EN)"

"""End-to-end against the REAL local Postgres incl. pgvector `chunks` (opt-in).

Run with: `RUN_E2E=1 uv run pytest tests/e2e -q` (needs backend/.env for DATABASE_URL; the LLM is
stubbed so assertions are deterministic — a live-LLM smoke is a separate eval). Skipped by default."""
import os
import random
import uuid

import pytest

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(os.getenv("RUN_E2E") != "1", reason="set RUN_E2E=1 to run e2e"),
]


async def test_merge_back_source_reads_vector_store():
    """merge-back reconstructs a real ingested source from the `chunks` table (no re-upload, doc 40)."""
    from app.db.session import dispose_engine, init_engine
    from app.services.merge_back_service import merge_back_source

    source_id = os.getenv("E2E_SOURCE_ID", "92b9cbc1-14c9-4a5a-a21f-2e63ccc50b70")
    init_engine()  # chunks live in Postgres now (ADR-018) — VectorRepo needs the engine
    try:
        doc = await merge_back_source(source_id, lang="id")
    finally:
        await dispose_engine()
    if doc.chunk_count == 0:
        pytest.skip(f"no chunks for source {source_id} (set E2E_SOURCE_ID)")
    assert doc.markdown.strip()
    assert doc.chunk_count > 0
    assert any(b.md for b in doc.blocks)


async def test_generation_persists_and_dedups_local_db():
    """Full data path against the real local DB: generate → persist → re-run dedups (skip_all)."""
    from app.db.session import dispose_engine, init_engine, session_scope
    from app.repositories.learning_repo import LearningRepo
    from app.schemas.exercise import GeneratedExercise
    from app.schemas.generation import GenerateParams
    from app.services.content_generation_service import ContentGenerationService

    init_engine()
    chapter_no = random.randint(900_000, 999_999)
    chapter_id: uuid.UUID | None = None

    async def chapter_text(_chapter):
        return "E2E CHAPTER MARKDOWN"

    items = [
        GeneratedExercise(
            type="mcq", skill="vocab", difficulty=2,
            content={"sentence_id": "わたしは 学生 ____ です。",
                     "options": [{"id": "です"}, {"id": "じゃ"}]},
            grading={"answer": 0}, explanation_id="buku", evidence_chunk_ids=["c1"],
        ),
    ]

    async def gen(_md, _params, _chapter_no=None):
        return items, (0, 0)

    try:
        async with session_scope() as session:
            ch = await LearningRepo(session).create_chapter(
                level="N5", chapter_no=chapter_no, title_id="E2E", title_en=None,
                order_index=chapter_no,
            )
            chapter_id = ch.id
            await session.commit()

        async with session_scope() as session:
            svc = ContentGenerationService(
                LearningRepo(session), chapter_text=chapter_text, generator=gen,
                model="e2e", commit=session.commit,
            )
            out1 = await svc.generate(chapter_id, GenerateParams(mode="topup"), requested_by=None)
        assert out1.status == "done" and out1.totals["created"] == 1

        async with session_scope() as session:
            repo = LearningRepo(session)
            rows = await repo.active_exercises(chapter_id)
            assert len(rows) == 1 and rows[0].type == "mcq" and rows[0].fingerprint
            # admin read paths used by the console
            by_chapter = await repo.exercises_by_chapter(chapter_id, status="active")
            assert len(by_chapter) == 1
            runs = await repo.runs_by_chapter(chapter_id)
            assert runs and runs[0].status == "done"
            counts = await repo.active_exercise_counts()
            assert counts.get(chapter_id) == 1

        # re-run the same batch → recognized as a whole-chapter duplicate, nothing inserted
        async with session_scope() as session:
            svc = ContentGenerationService(
                LearningRepo(session), chapter_text=chapter_text, generator=gen,
                model="e2e", commit=session.commit,
            )
            out2 = await svc.generate(chapter_id, GenerateParams(mode="topup"), requested_by=None)
        assert out2.totals["batch_action"] == "skip_all"
        assert out2.totals["created"] == 0
    finally:
        if chapter_id is not None:
            async with session_scope() as session:
                ch = await LearningRepo(session).get_chapter(chapter_id)
                if ch is not None:
                    await session.delete(ch)   # cascades exercises + runs
                    await session.commit()
        await dispose_engine()

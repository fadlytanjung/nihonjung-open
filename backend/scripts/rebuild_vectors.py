"""Rebuild the pgvector `chunks` from the parser cache — never calls a parser (ADR-018, doc 09 §6).

The vectors are derived data: every ready source's native parse is kept in `raw_parses`, so losing
the vector store means re-embedding, not re-parsing. This replays
`ingestion_service.reindex_source` per source (IR -> chunk -> translate -> embed -> replace),
**oldest first**, so a chunk id shared by two same-named sources ends up owned by the same source
as it was at ingest. Costs Gemini embeddings (+ translations for sources with `translate_to`),
never LlamaParse/LandingAI credits.

Resumable: a source that already has chunks is skipped (each source is written in one commit, so
it has either none or all of them) unless `--all`/`--id`.

⚠️  Runs against whatever DATABASE_URL your env points at. Run `--dry-run` first.

    uv run python -m scripts.rebuild_vectors --dry-run     # plan + counts, writes nothing
    uv run python -m scripts.rebuild_vectors               # ready sources that have no chunks
    uv run python -m scripts.rebuild_vectors --limit 3     # small test batch
    uv run python -m scripts.rebuild_vectors --all         # re-embed every ready source
    uv run python -m scripts.rebuild_vectors --id <uuid>   # one source
"""
import argparse
import asyncio
import time
import uuid

from sqlalchemy import func, select, text

from app.core.config import get_settings
from app.db.session import dispose_engine, init_engine, session_scope
from app.models import Chunk, Source
from app.services.ingestion_service import reindex_source

# exercise evidence ids that look like chunk UUIDs but don't resolve (legacy `page-N` refs ignored)
_DANGLING_EVIDENCE = text("""
    SELECT count(*) FROM (SELECT unnest(evidence_chunk_ids) AS id FROM exercises) e
    WHERE e.id ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
      AND NOT EXISTS (SELECT 1 FROM chunks c WHERE c.id = e.id::uuid)
""")


async def _targets(only_id: uuid.UUID | None) -> list[tuple[uuid.UUID, str, int, bool, int]]:
    """(id, name, chunks stored, has cached parse, recorded chunk_count) for ready material,
    oldest first."""
    async with session_scope() as s:
        stored = dict((await s.execute(
            select(Chunk.source_id, func.count()).group_by(Chunk.source_id)
        )).tuples().all())
        q = select(Source.id, Source.original_name, Source.raw_parse_id, Source.chunk_count).where(
            Source.status == "ready", Source.kind == "material"
        )
        if only_id:
            q = q.where(Source.id == only_id)
        rows = (await s.execute(q.order_by(Source.created_at))).tuples().all()
        return [(sid, name, stored.get(sid, 0), raw is not None, n) for sid, name, raw, n in rows]


async def _report() -> None:
    async with session_scope() as s:
        total = await s.scalar(select(func.count()).select_from(Chunk))
        dangling = await s.scalar(_DANGLING_EVIDENCE)
    print(f"chunks in store: {total}")
    print(f"exercise evidence ids not found in chunks: {dangling}"
          + ("" if not dangling else "  (translated chunks get new ids on re-translation, doc 09 §2)"))


async def main() -> None:
    ap = argparse.ArgumentParser(description="Rebuild pgvector chunks from the parser cache.")
    ap.add_argument("--id", type=uuid.UUID, default=None, help="rebuild a single source id")
    ap.add_argument("--all", action="store_true", help="re-embed sources that already have chunks")
    ap.add_argument("--limit", type=int, default=None, help="cap sources this run")
    ap.add_argument("--dry-run", action="store_true", help="show the plan, write nothing")
    args = ap.parse_args()

    init_engine()
    try:
        print(f"database: {get_settings().database_url.rsplit('@', 1)[-1]}")
        rows = await _targets(args.id)
        no_cache = [(sid, name) for sid, name, _, cached, _ in rows if not cached]
        todo = [(sid, name, was) for sid, name, stored, cached, was in rows
                if cached and (args.all or args.id or stored == 0)]
        if args.limit is not None:
            todo = todo[: args.limit]
        print(f"ready sources: {len(rows)} | to rebuild: {len(todo)} | "
              f"already have chunks: {sum(1 for r in rows if r[2])} | no cached parse: {len(no_cache)}")
        for sid, name in no_cache:
            print(f"  ! no cached parse, skipped: {name} ({sid})")

        if not args.dry_run:
            failed: list[tuple[str, str]] = []
            for i, (sid, name, was) in enumerate(todo, 1):
                t0 = time.monotonic()
                try:
                    n = await reindex_source(sid)
                    drift = "" if n == was else f"  (sources.chunk_count was {was})"
                    print(f"[{i}/{len(todo)}] {name}: {n} vectors ({time.monotonic() - t0:.0f}s){drift}")
                except Exception as e:  # noqa: BLE001 — keep going; report at the end
                    failed.append((name, str(e)[:200]))
                    print(f"[{i}/{len(todo)}] {name}: FAILED {e}")
            print(f"\nrebuilt {len(todo) - len(failed)}/{len(todo)}")
            for name, err in failed:
                print(f"  failed: {name}: {err}")
        await _report()
    finally:
        await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())

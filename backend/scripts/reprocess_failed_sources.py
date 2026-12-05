"""Re-run ingestion for sources stuck in status='failed'.

Most failed because LlamaParse credit was exhausted (HTTP 402); with a fresh LLAMA_CLOUD_API_KEY
they parse fine. For each failed **material** source this mirrors the admin reingest endpoint —
reset to `pending`/clear error, then run `run_ingestion` (re-parse → chunk → embed → re-upsert to
the `chunks` table → status `ready`/`failed`) — processed **sequentially** so cost is controlled and progress
is visible. Idempotent and safe to re-run; a source that fails again just stays `failed`.

⚠️  Runs against whatever DATABASE_URL / GCS / LlamaParse your environment points at, and
    spends LlamaParse + Gemini credits. Confirm you are targeting the intended resources first
    (`--dry-run` lists targets without running anything).

    uv run python -m scripts.reprocess_failed_sources --dry-run     # list, don't run
    uv run python -m scripts.reprocess_failed_sources --limit 3     # small test batch
    uv run python -m scripts.reprocess_failed_sources               # all failed
    uv run python -m scripts.reprocess_failed_sources --id <uuid>   # one source
"""
import argparse
import asyncio
import uuid

from sqlalchemy import select

from app.db.session import dispose_engine, init_engine, session_scope
from app.models import Source
from app.services.ingestion_service import run_ingestion


async def _targets(only_id: uuid.UUID | None) -> list[tuple[uuid.UUID, str]]:
    async with session_scope() as s:
        q = select(Source.id, Source.original_name)
        if only_id:
            q = q.where(Source.id == only_id)
        else:
            q = q.where(Source.status == "failed", Source.kind == "material").order_by(
                Source.created_at
            )
        return [(r[0], r[1]) for r in (await s.execute(q)).all()]


async def _reset_pending(source_id: uuid.UUID) -> None:
    async with session_scope() as s:
        src = await s.get(Source, source_id)
        if src is not None:
            src.status, src.error = "pending", None
            await s.commit()


async def _status(source_id: uuid.UUID) -> str:
    async with session_scope() as s:
        src = await s.get(Source, source_id)
        return src.status if src else "?"


async def main() -> None:
    ap = argparse.ArgumentParser(description="Re-run ingestion for failed sources.")
    ap.add_argument("--id", type=uuid.UUID, default=None, help="reprocess a single source id")
    ap.add_argument("--limit", type=int, default=None, help="cap sources this run")
    ap.add_argument("--dry-run", action="store_true", help="list targets, run nothing")
    args = ap.parse_args()

    init_engine()
    ok = still_failed = 0
    try:
        targets = await _targets(args.id)
        if args.limit is not None:
            targets = targets[: args.limit]
        print(f"{len(targets)} source(s) to reprocess:")
        for _sid, name in targets:
            print(f"  - {name}")
        if args.dry_run or not targets:
            return
        for sid, name in targets:
            print(f"\n>>> {name} ({sid})")
            await _reset_pending(sid)
            await run_ingestion(sid)  # sets status ready/failed internally; never raises
            outcome = await _status(sid)
            print(f"<<< {name}: {outcome}")
            ok += outcome == "ready"
            still_failed += outcome == "failed"
    finally:
        await dispose_engine()
    print(f"\ndone: {ok} ready, {still_failed} still failed, {ok + still_failed} processed")


if __name__ == "__main__":
    asyncio.run(main())

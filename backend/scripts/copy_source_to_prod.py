#!/usr/bin/env python
"""Copy ingested **source + parser cache** rows from LOCAL Postgres → PROD Postgres.

Why
---
Vectors live in each env's own Postgres (pgvector ``chunks``, ADR-018). Re-ingesting on prod would
re-run LlamaParse + embed and double-spend. This script copies the rows ingestion produced —
including the source's ``chunks`` (embeddings) — so prod serves search / merge-back / evidence
lookups without re-parsing or re-embedding.

What we copy (ingestion slice only)
-----------------------------------
Per material ``source_id`` (FK-safe order):

1. ``parent`` ``sources`` row when ``parent_source_id`` points at a staged original (GCS metadata)
2. ``raw_parses`` — cached parser JSON for this source (skip if NULL / already copied)
3. ``sources`` — the material (or original) row itself
4. ``kanji`` — glyphs referenced by this source's ``kanji_sources`` (insert-if-missing)
5. ``chunks`` — the source's vectors (generated filter columns are recomputed by prod)
6. ``kanji_sources`` / ``vocab`` — rows WHERE ``source_id = :id``

What we **never** copy (run those workflows on prod instead)
------------------------------------------------------------
Learning-content / post-ingestion admin work — **not** part of the ingest artifact:

``chapters``, ``exercises``, ``generation_runs``, ``exercise_revisions``,
``exercise_attempts``, ``exercise_feedback``, ``lesson_progress``, ``audio_assets``, …

Also skipped: ``examples`` (no longer keyed by ``source_id``; filled by kanji explain, not ingest).

GCS objects must already exist at the copied ``gcs_path`` (same bucket). ``owner_id`` is copied
verbatim — chunk payloads carry the same owner filter (ADR-009).

Usage
-----
    uv run python scripts/copy_source_to_prod.py                         # dry-run (default id)
    uv run python scripts/copy_source_to_prod.py --source-id <uuid>      # dry-run one source
    uv run python scripts/copy_source_to_prod.py --source-id <uuid> --yes
    uv run python scripts/copy_source_to_prod.py --family --source-id <original-uuid> --yes
        # copy staged original + every ingested material child
    uv run python scripts/copy_source_to_prod.py --family --source-id <original-uuid> --sync-metadata --yes
        # also UPDATE parent_source_id / lesson on prod rows that already existed (pre-parent era)
    uv run python scripts/copy_source_to_prod.py --audit
        # show missing rows + metadata drift (no writes)

Env: LOCAL ``backend/.env`` (``DATABASE_URL``), PROD ``backend/.env.production``.
Every insert uses ``ON CONFLICT DO NOTHING`` — safe to re-run.

Full runbook: ``backend/docs/43-source-promote-local-to-prod.md``.
"""
from __future__ import annotations

import argparse
import asyncio
import re
import sys
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import asyncpg

BACKEND_DIR = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE_ID = "542bad11-d517-4c13-aa21-b0304b69e884"

# Explicit guardrail — document only; these tables are never queried by this script.
_EXCLUDED_LEARNING_TABLES = (
    "chapters",
    "exercises",
    "generation_runs",
    "exercise_revisions",
    "exercise_attempts",
    "exercise_feedback",
    "lesson_progress",
    "audio_assets",
)


def _database_url(env_file: Path) -> str:
    if not env_file.exists():
        sys.exit(f"env file not found: {env_file}")
    url = ""
    for line in env_file.read_text().splitlines():
        m = re.match(r"\s*DATABASE_URL\s*=\s*(.+?)\s*$", line)
        if m:
            url = m.group(1).strip().strip('"').strip("'")
    if not url:
        sys.exit(f"DATABASE_URL not set in {env_file}")
    return re.sub(r"^postgresql\+\w+://", "postgresql://", url)


@dataclass
class CopyStep:
    table: str
    where: str
    args: list
    note: str = ""


@dataclass
class CopyPlan:
    source_ids: list[str] = field(default_factory=list)
    steps: list[CopyStep] = field(default_factory=list)
    raw_parse_ids: set[str] = field(default_factory=set)


async def _fetch_source(conn: asyncpg.Connection, source_id: str) -> asyncpg.Record | None:
    return await conn.fetchrow("SELECT * FROM sources WHERE id = $1", uuid.UUID(source_id))


async def _material_children(conn: asyncpg.Connection, original_id: str) -> list[str]:
    rows = await conn.fetch(
        """
        SELECT id FROM sources
        WHERE parent_source_id = $1 AND kind = 'material' AND status = 'ready'
        ORDER BY page_start NULLS FIRST, created_at
        """,
        uuid.UUID(original_id),
    )
    return [str(r["id"]) for r in rows]


def _append_source_row(plan: CopyPlan, source_id: str, *, note: str = "") -> None:
    if source_id in plan.source_ids:
        return
    plan.source_ids.append(source_id)
    plan.steps.append(
        CopyStep("sources", "WHERE id = $1", [uuid.UUID(source_id)], note=note)
    )


async def _append_material_ingest(
    local: asyncpg.Connection,
    plan: CopyPlan,
    source_id: str,
    raw_parse_id: str | None,
) -> None:
    if source_id in plan.source_ids:
        return
    plan.source_ids.append(source_id)

    if raw_parse_id and raw_parse_id not in plan.raw_parse_ids:
        plan.raw_parse_ids.add(raw_parse_id)
        plan.steps.append(
            CopyStep("raw_parses", "WHERE id = $1", [uuid.UUID(raw_parse_id)], note="parser cache")
        )

    plan.steps.append(CopyStep("sources", "WHERE id = $1", [uuid.UUID(source_id)]))

    uid = uuid.UUID(source_id)
    plan.steps.append(CopyStep("chunks", "WHERE source_id = $1", [uid], note="vectors (ADR-018)"))
    chars = [
        r["char"]
        for r in await local.fetch("SELECT char FROM kanji_sources WHERE source_id = $1", uid)
    ]
    if chars:
        plan.steps.append(
            CopyStep("kanji", "WHERE char = ANY($1::text[])", [chars], note="insert-if-missing")
        )
    plan.steps.append(CopyStep("kanji_sources", "WHERE source_id = $1", [uid]))
    plan.steps.append(CopyStep("vocab", "WHERE source_id = $1", [uid]))


async def build_plan(
    local: asyncpg.Connection,
    root_id: str,
    *,
    family: bool,
) -> CopyPlan:
    src = await _fetch_source(local, root_id)
    if src is None:
        sys.exit(f"source {root_id} not found in LOCAL db")

    plan = CopyPlan()
    kind = src["kind"] or "material"

    if family and kind == "original":
        _append_source_row(plan, root_id, note="staged original (GCS metadata)")
        for child_id in await _material_children(local, root_id):
            child = await _fetch_source(local, child_id)
            if child is None:
                continue
            raw = str(child["raw_parse_id"]) if child.get("raw_parse_id") else None
            await _append_material_ingest(local, plan, child_id, raw)
        return plan

    if kind == "original" and not family:
        print(
            "note: source is kind='original' (not ingested itself). "
            "Use --family to copy all ready material children, or pass a material --source-id.",
        )
        _append_source_row(plan, root_id, note="staged original only")
        return plan

    parent_id = str(src["parent_source_id"]) if src.get("parent_source_id") else None
    if parent_id:
        _append_source_row(plan, parent_id, note="parent original")
    raw_parse_id = str(src["raw_parse_id"]) if src.get("raw_parse_id") else None
    await _append_material_ingest(local, plan, root_id, raw_parse_id)
    return plan


async def _copy_table(
    local: asyncpg.Connection,
    prod: asyncpg.Connection,
    step: CopyStep,
    *,
    commit: bool,
) -> tuple[int, int]:
    table, where, args = step.table, step.where, step.args
    # Stored columns only: GENERATED columns (chunks filters) can't be inserted — prod recomputes
    # them. pgvector has no asyncpg codec, so vectors travel as text and are cast back.
    meta = await local.fetch(
        "SELECT column_name, udt_name FROM information_schema.columns WHERE table_schema = 'public'"
        " AND table_name = $1 AND is_generated = 'NEVER' ORDER BY ordinal_position",
        table,
    )
    cols = [m["column_name"] for m in meta]
    vector_cols = {m["column_name"] for m in meta if m["udt_name"] == "vector"}
    select_list = ", ".join(f'"{c}"::text AS "{c}"' if c in vector_cols else f'"{c}"' for c in cols)
    rows = await local.fetch(f"SELECT {select_list} FROM {table} {where}", *args)
    if not rows:
        return 0, 0
    existing = await prod.fetchval(f"SELECT count(*) FROM {table} {where}", *args)
    if commit:
        collist = ", ".join(f'"{c}"' for c in cols)
        placeholders = ", ".join(
            f"${i + 1}::vector" if c in vector_cols else f"${i + 1}" for i, c in enumerate(cols)
        )
        stmt = f"INSERT INTO {table} ({collist}) VALUES ({placeholders}) ON CONFLICT DO NOTHING"
        await prod.executemany(stmt, [tuple(r[c] for c in cols) for r in rows])
    return len(rows), int(existing or 0)


async def _sync_metadata(
    local: asyncpg.Connection,
    prod: asyncpg.Connection,
    source_ids: list[str],
    *,
    commit: bool,
) -> int:
    """Align kind / parent_source_id / lesson on prod with local for rows that already exist."""
    updated = 0
    for sid in source_ids:
        uid = uuid.UUID(sid)
        if await prod.fetchval("SELECT 1 FROM sources WHERE id = $1", uid) is None:
            continue
        row = await local.fetchrow(
            "SELECT kind, parent_source_id, lesson FROM sources WHERE id = $1", uid
        )
        if row is None:
            continue
        prod_row = await prod.fetchrow(
            "SELECT kind, parent_source_id, lesson FROM sources WHERE id = $1", uid
        )
        if (
            prod_row["kind"] == row["kind"]
            and prod_row["parent_source_id"] == row["parent_source_id"]
            and prod_row["lesson"] == row["lesson"]
        ):
            continue
        updated += 1
        if commit:
            await prod.execute(
                """
                UPDATE sources
                SET kind = $2, parent_source_id = $3, lesson = $4
                WHERE id = $1
                """,
                uid,
                row["kind"],
                row["parent_source_id"],
                row["lesson"],
            )
    return updated


async def audit(local: asyncpg.Connection, prod: asyncpg.Connection) -> None:
    local_rows = await local.fetch(
        "SELECT id, kind, status, file_name, lesson, parent_source_id, chunk_count FROM sources"
    )
    prod_ids = {str(r["id"]) for r in await prod.fetch("SELECT id FROM sources")}
    missing_ready: list[asyncpg.Record] = []
    metadata_drift: list[asyncpg.Record] = []

    for r in local_rows:
        sid = str(r["id"])
        if sid not in prod_ids:
            if r["status"] == "ready" and (r["chunk_count"] or 0) > 0:
                missing_ready.append(r)
            continue
        p = await prod.fetchrow(
            "SELECT kind, parent_source_id, lesson FROM sources WHERE id = $1", r["id"]
        )
        if (
            p["kind"] != r["kind"]
            or p["parent_source_id"] != r["parent_source_id"]
            or p["lesson"] != r["lesson"]
        ):
            metadata_drift.append(r)

    print(f"LOCAL={len(local_rows)}  PROD={len(prod_ids)}  missing_ready={len(missing_ready)}  metadata_drift={len(metadata_drift)}")
    if missing_ready:
        print("\n--- Missing on prod (ready, would copy) ---")
        for r in missing_ready[:30]:
            print(
                f"  {r['id']}  L{r['lesson']}  chunks={r['chunk_count']}  "
                f"parent={r['parent_source_id']}  {r['file_name'][:55]}"
            )
        if len(missing_ready) > 30:
            print(f"  … and {len(missing_ready) - 30} more")
    if metadata_drift:
        print("\n--- Metadata drift (use --sync-metadata) ---")
        for r in metadata_drift[:30]:
            p = await prod.fetchrow(
                "SELECT kind, parent_source_id, lesson FROM sources WHERE id = $1", r["id"]
            )
            print(f"  {r['id']}  {r['file_name'][:40]}")
            print(f"    local: kind={r['kind']} parent={r['parent_source_id']} lesson={r['lesson']}")
            print(f"    prod:  kind={p['kind']} parent={p['parent_source_id']} lesson={p['lesson']}")


async def run(
    source_id: str,
    *,
    commit: bool,
    family: bool,
    sync_metadata: bool,
) -> None:
    local = await asyncpg.connect(_database_url(BACKEND_DIR / ".env"), statement_cache_size=0)
    prod = await asyncpg.connect(
        _database_url(BACKEND_DIR / ".env.production"), statement_cache_size=0
    )
    try:
        src = await _fetch_source(local, source_id)
        if src is None:
            sys.exit(f"source {source_id} not found in LOCAL db")

        print(
            f"root source: {src['file_name']!r}  kind={src.get('kind', 'material')}  "
            f"status={src['status']}  lesson={src.get('lesson')}  "
            f"chunks={src.get('chunk_count', 0)}  parent={src.get('parent_source_id')}"
        )
        if src["kind"] == "material" and src["status"] != "ready":
            print(f"warning: material source status={src['status']!r} (expected 'ready')")

        plan = await build_plan(local, source_id, family=family)
        mode = "WRITE" if commit else "DRY-RUN"
        print(f"\n[{mode}] ingestion copy — {len(plan.source_ids)} source row(s)")
        print("Excluded (generate/publish on prod): " + ", ".join(_EXCLUDED_LEARNING_TABLES[:4]) + ", …")
        print("-" * 72)

        tx = prod.transaction() if commit else None
        if tx:
            await tx.start()
        try:
            for step in plan.steps:
                found, already = await _copy_table(local, prod, step, commit=commit)
                new = max(found - already, 0)
                verb = "inserted" if commit else "would insert"
                tag = f"  ({step.note})" if step.note else ""
                print(
                    f"  {step.table:<14} local={found:<5} prod_existing={already:<5} "
                    f"{verb}≈{new}{tag}"
                )
            if tx:
                await tx.commit()
        except Exception:
            if tx:
                await tx.rollback()
            raise

        print("-" * 72)
        if sync_metadata and plan.source_ids:
            n = await _sync_metadata(local, prod, plan.source_ids, commit=commit)
            verb = "updated" if commit else "would update"
            print(f"metadata sync: {verb} {n} source row(s) (kind / parent_source_id / lesson)")
        print("done." if commit else "dry-run only — re-run with --yes to write to prod.")
    finally:
        await local.close()
        await prod.close()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source-id", default=DEFAULT_SOURCE_ID, help="material source UUID (or original with --family)")
    ap.add_argument(
        "--family",
        action="store_true",
        help="when --source-id is kind=original, copy it plus every ready material child",
    )
    ap.add_argument(
        "--sync-metadata",
        action="store_true",
        help="after copy, UPDATE kind/parent_source_id/lesson on prod for sources in the plan",
    )
    ap.add_argument(
        "--audit",
        action="store_true",
        help="compare local vs prod (missing + metadata drift); no --source-id copy",
    )
    ap.add_argument("--yes", action="store_true", help="actually write to prod (default: dry-run)")
    args = ap.parse_args()

    async def _main() -> None:
        local = await asyncpg.connect(_database_url(BACKEND_DIR / ".env"), statement_cache_size=0)
        prod = await asyncpg.connect(
            _database_url(BACKEND_DIR / ".env.production"), statement_cache_size=0
        )
        try:
            if args.audit:
                await audit(local, prod)
                return
            await run(
                args.source_id,
                commit=args.yes,
                family=args.family,
                sync_metadata=args.sync_metadata,
            )
        finally:
            await local.close()
            await prod.close()

    asyncio.run(_main())


if __name__ == "__main__":
    main()

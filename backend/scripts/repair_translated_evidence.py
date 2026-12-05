"""Re-point exercise evidence at re-translated chunks after a vector rebuild (ADR-018, doc 09 §6).

Why: a translated chunk's id hashes its *translated* text (doc 09 §2). A rebuild re-translates, so
an `en` chunk can come back with a new id, and `exercises.evidence_chunk_ids` that cited it dangle.
Evidence is resolved per page in both languages (doc 40), so each dangling `en` ref is the
translation of an `id` ref the exercise still holds: same source, page and chunk_index.

Repair, per exercise: drop the dangling UUID refs and add the `en` counterparts of its resolving
`id` refs that it doesn't cite yet. It is applied **only** when the counts match exactly (one
counterpart per dangling ref); anything else is reported and left untouched. Non-UUID legacy refs
(`page-N`, section titles) are kept as-is. Idempotent.

⚠️  Runs against whatever DATABASE_URL your env points at. Run `--dry-run` first.

    uv run python -m scripts.repair_translated_evidence --dry-run
    uv run python -m scripts.repair_translated_evidence
"""
import argparse
import asyncio

from sqlalchemy import select, text

from app.core.config import get_settings
from app.db.session import dispose_engine, init_engine, session_scope
from app.models import Exercise

# For every exercise with dangling UUID refs: its dangling refs, and the `en` twins of its
# resolving `id` refs that it doesn't already cite (ordered like the `id` refs).
_PLAN = text("""
WITH refs AS (
  SELECT e.id AS ex, x.ord, x.ref, c.id IS NOT NULL AS ok, c.lang, c.source_id, c.page, c.chunk_index
  FROM exercises e
  CROSS JOIN LATERAL unnest(e.evidence_chunk_ids) WITH ORDINALITY AS x(ref, ord)
  LEFT JOIN chunks c ON c.id::text = x.ref
  WHERE x.ref ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
), broken AS (
  SELECT ex, array_agg(ref ORDER BY ord) AS dangling FROM refs WHERE NOT ok GROUP BY ex
)
SELECT b.ex, b.dangling,
       coalesce((SELECT array_agg(en.id::text ORDER BY i.ord)
                 FROM refs i JOIN chunks en
                   ON en.source_id = i.source_id AND en.page IS NOT DISTINCT FROM i.page
                  AND en.chunk_index = i.chunk_index AND en.lang = 'en'
                 WHERE i.ex = b.ex AND i.ok AND i.lang = 'id'
                   AND NOT EXISTS (SELECT 1 FROM refs k WHERE k.ex = b.ex AND k.ref = en.id::text)),
                '{}') AS counterparts
FROM broken b
""")


async def main() -> None:
    ap = argparse.ArgumentParser(description="Repair evidence refs to re-translated chunks.")
    ap.add_argument("--dry-run", action="store_true", help="report the plan, write nothing")
    args = ap.parse_args()

    init_engine()
    try:
        print(f"database: {get_settings().database_url.rsplit('@', 1)[-1]}")
        async with session_scope() as s:
            plan = (await s.execute(_PLAN)).all()
            fixable = [(ex, d, c) for ex, d, c in plan if len(d) == len(c)]
            skipped = [(ex, d, c) for ex, d, c in plan if len(d) != len(c)]
            print(f"exercises with dangling refs: {len(plan)} | repairable: {len(fixable)} "
                  f"({sum(len(d) for _, d, _ in fixable)} refs) | skipped (counts differ): {len(skipped)}")
            for ex, d, c in skipped:
                print(f"  skip {ex}: {len(d)} dangling vs {len(c)} counterparts")
            if args.dry_run or not fixable:
                return
            for ex_id, dangling, counterparts in fixable:
                ex = await s.scalar(select(Exercise).where(Exercise.id == ex_id))
                if ex is None:
                    continue
                gone = set(dangling)
                kept = [r for r in ex.evidence_chunk_ids if r not in gone]
                ex.evidence_chunk_ids = kept + [c for c in counterparts if c not in kept]
            await s.commit()
            print(f"repaired {len(fixable)} exercises")
    finally:
        await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())

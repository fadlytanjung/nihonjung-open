"""Backfill missing kanji data via LLM (+ optional Tavily web grounding) — doc 37.

Sweeps the `kanji` table for glyphs that aren't quizzable (no readings, or no meaning) and enriches
them, merging into shared content (fill-empty-only, never clobbers owner/material data). Idempotent
and safe to re-run; a `--limit` keeps a run bounded (token cost).

    uv run python -m scripts.enrich_kanji            # enrich all incomplete glyphs
    uv run python -m scripts.enrich_kanji --limit 20 # cap this run
    uv run python -m scripts.enrich_kanji --char 勉  # one glyph
    uv run python -m scripts.enrich_kanji --force    # re-enrich even complete glyphs
"""
import argparse
import asyncio

from sqlalchemy import select

from app.db.session import dispose_engine, init_engine, session_scope
from app.models.content import Kanji
from app.services.kanji_enrich_service import KanjiEnrichService


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--char", help="enrich a single glyph")
    ap.add_argument("--limit", type=int, default=None, help="max glyphs to enrich this run")
    ap.add_argument("--force", action="store_true", help="re-enrich even complete glyphs")
    args = ap.parse_args()

    init_engine()
    enriched = 0
    try:
        async with session_scope() as s:
            svc = KanjiEnrichService(s)
            if args.char:
                chars = [args.char]
            else:
                rows = list((await s.execute(select(Kanji))).scalars().all())
                chars = [
                    r.char for r in rows if args.force or KanjiEnrichService.is_incomplete(r)
                ]
            if args.limit is not None:
                chars = chars[: args.limit]
            print(f"enriching {len(chars)} glyph(s)…")
            for ch in chars:
                row = await svc.enrich(ch, force=args.force)
                ok = row is not None and not KanjiEnrichService.is_incomplete(row)
                enriched += int(ok)
                print(f"  {ch}  -> {'ok' if ok else 'still incomplete'}"
                      f"  on={row.on_yomi if row else []} kun={row.kun_yomi if row else []}")
    finally:
        await dispose_engine()
    print(f"done: {enriched} glyph(s) now quizzable")


if __name__ == "__main__":
    asyncio.run(main())

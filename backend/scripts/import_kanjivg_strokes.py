"""Seed the kanji_strokes catalog from KanjiVG (doc 45).

Fills stroke-order data for glyphs the hanzi-writer CDN lacks (kokuji like 働/峠/込) by converting
KanjiVG SVGs into hanzi-writer's shape and storing them as `source='kanjivg'`. Glyphs the CDN has
are left to the runtime lazy-cache (`GET /kanji/:char/strokes`); pass `--gaps-only` to skip them
here.

    uv run python -m scripts.import_kanjivg_strokes 働 峠 込              # explicit list
    uv run python -m scripts.import_kanjivg_strokes --char 働            # one glyph
    uv run python -m scripts.import_kanjivg_strokes --missing            # every kanji-table glyph w/o a row
    uv run python -m scripts.import_kanjivg_strokes --missing --gaps-only  # only those the CDN also lacks
    uv run python -m scripts.import_kanjivg_strokes --missing --limit 50
    uv run python -m scripts.import_kanjivg_strokes --char 働 --force    # re-import an existing row
"""
import argparse
import asyncio

import httpx
from sqlalchemy import select

from app.db.session import dispose_engine, init_engine, session_scope
from app.models.content import Kanji, KanjiStroke
from app.providers import hanzi_writer
from app.repositories.kanji_stroke_repo import KanjiStrokeRepo
from scripts.kanjivg import kanjivg_to_hanzi, kanjivg_url


async def _fetch_kanjivg(client: httpx.AsyncClient, char: str) -> str | None:
    try:
        resp = await client.get(kanjivg_url(char))
    except Exception:  # noqa: BLE001 — a network blip on one glyph shouldn't abort the sweep
        return None
    return resp.text if resp.status_code == 200 else None


async def main() -> None:
    ap = argparse.ArgumentParser(description="Seed kanji_strokes from KanjiVG (doc 45).")
    ap.add_argument("chars", nargs="*", help="explicit glyphs to import")
    ap.add_argument("--char", help="import a single glyph")
    ap.add_argument(
        "--missing", action="store_true",
        help="import every kanji-table glyph that has no stroke row yet",
    )
    ap.add_argument(
        "--gaps-only", action="store_true",
        help="skip glyphs the hanzi-writer CDN already has (let the runtime cache them)",
    )
    ap.add_argument("--limit", type=int, default=None, help="cap glyphs this run")
    ap.add_argument("--force", action="store_true", help="re-import even glyphs that already have a row")
    args = ap.parse_args()

    init_engine()
    done = skipped = failed = 0
    try:
        async with session_scope() as s:
            repo = KanjiStrokeRepo(s)
            if args.chars or args.char:
                targets = [*args.chars, *([args.char] if args.char else [])]
            elif args.missing:
                kanji = list((await s.execute(select(Kanji.char))).scalars().all())
                existing = set((await s.execute(select(KanjiStroke.char))).scalars().all())
                targets = [c for c in kanji if args.force or c not in existing]
            else:
                ap.error("pass glyphs, --char, or --missing")
            if args.limit is not None:
                targets = targets[: args.limit]

            print(f"importing {len(targets)} glyph(s) from KanjiVG…")
            async with httpx.AsyncClient(timeout=20.0) as client:
                for ch in targets:
                    if not args.force and await repo.get(ch) is not None:
                        skipped += 1
                        continue
                    if args.gaps_only and await hanzi_writer.fetch_stroke_data(ch) is not None:
                        skipped += 1
                        print(f"  {ch}  -> skip (CDN has it)")
                        continue
                    svg = await _fetch_kanjivg(client, ch)
                    if svg is None:
                        failed += 1
                        print(f"  {ch}  -> KanjiVG miss")
                        continue
                    try:
                        data = kanjivg_to_hanzi(svg)
                    except Exception as exc:  # noqa: BLE001 — log + keep sweeping
                        failed += 1
                        print(f"  {ch}  -> convert failed: {exc}")
                        continue
                    await repo.upsert(ch, data, source="kanjivg")
                    done += 1
                    print(f"  {ch}  -> ok ({len(data['strokes'])} strokes)")
            await s.commit()
    finally:
        await dispose_engine()
    print(f"done: {done} imported, {skipped} skipped, {failed} failed")


if __name__ == "__main__":
    asyncio.run(main())

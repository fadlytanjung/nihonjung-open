"""Backfill `kanji.strokes` from the same stroke sources the writer uses (doc 45).

Most kanji rows have `strokes = NULL`: the LLM card extraction only fills it "if unambiguous", and
the planned KANJIDIC2 enrichment (doc 21) isn't wired yet. We derive the count from the exact data
the learner sees drawn, in order of preference:
  1. **hanzi-writer-data** (Chinese-derived CDN) — `len(strokes)`,
  2. **KanjiVG** — stroke count = number of `<path>` elements (covers Japanese shinjitai/kokuji the
     Chinese set lacks, e.g. 働/楽/発),
  3. a tiny hardcoded safety net for anything both miss.

Idempotent. By default only fills NULLs; `--all` re-derives every row.
Run:  uv run python -m scripts.backfill_kanji_strokes  [--all]
"""
import argparse
import asyncio
import re

import httpx
from sqlalchemy import select

from app.db.session import dispose_engine, init_engine, session_scope
from app.models import Kanji

DATA_CDN = "https://cdn.jsdelivr.net/npm/hanzi-writer-data@2.0"
KANJIVG_GH = "https://cdn.jsdelivr.net/gh/KanjiVG/kanjivg@master/kanji"
_PATH_TAG = re.compile(r"<path\b")

# Last-resort counts for glyphs both sources somehow miss (KANJIDIC2-authoritative).
_FALLBACK: dict[str, int] = {
    "価": 8, "歳": 13, "気": 6, "査": 9, "黒": 11, "図": 7, "菓": 11,
    "雑": 14, "関": 14, "帯": 10, "売": 7, "粧": 12, "鞄": 14,
}


async def _kanjivg_count(client: httpx.AsyncClient, char: str) -> int | None:
    """Stroke count from KanjiVG = number of stroke `<path>`s (numbers are `<text>`, not paths)."""
    try:
        resp = await client.get(f"{KANJIVG_GH}/{ord(char):05x}.svg")
        if resp.status_code == 200:
            return len(_PATH_TAG.findall(resp.text)) or None
    except Exception:
        pass
    return None


async def _stroke_count(client: httpx.AsyncClient, char: str) -> int | None:
    try:
        resp = await client.get(f"{DATA_CDN}/{char}.json")
        if resp.status_code == 200:
            strokes = resp.json().get("strokes")
            if isinstance(strokes, list) and strokes:
                return len(strokes)
    except Exception:
        pass
    return await _kanjivg_count(client, char) or _FALLBACK.get(char)


async def _run(fill_all: bool) -> None:
    init_engine()
    updated = missing = 0
    try:
        async with session_scope() as s:
            q = select(Kanji)
            if not fill_all:
                q = q.where(Kanji.strokes.is_(None))
            rows = list((await s.scalars(q)).all())
            async with httpx.AsyncClient(timeout=20.0) as client:
                for k in rows:
                    n = await _stroke_count(client, k.char)
                    if n is None:
                        missing += 1
                        continue
                    if k.strokes != n:
                        k.strokes = n
                        updated += 1
            await s.commit()
        print(f"backfilled strokes: {updated} updated, {missing} unresolved, {len(rows)} checked")
    finally:
        await dispose_engine()


def main() -> None:
    ap = argparse.ArgumentParser(description="Backfill kanji.strokes from KanjiVG")
    ap.add_argument("--all", action="store_true", help="re-derive all rows, not just NULLs")
    args = ap.parse_args()
    asyncio.run(_run(args.all))


if __name__ == "__main__":
    main()

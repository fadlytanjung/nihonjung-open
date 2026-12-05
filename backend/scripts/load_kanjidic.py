"""Fill kanji reference data from KANJIDIC2 + translate the Indonesian gloss (doc 21 §4).

Two phases, both EMPTY-only (never clobber curated material data):
  1. **KANJIDIC2** (authoritative, free, EDRDG/CC-BY-SA): on/kun readings, English meaning, stroke
     count. on_yomi stays katakana; kun affix markers (`-`) are stripped (the okurigana `.` is
     kept — `normalize_reading` drops it at compare time).
  2. **LLM translation** of `meaning_id` (Indonesian) for glyphs that now have an English meaning
     but no Indonesian one — KANJIDIC2 has no Indonesian. Skipped with `--no-translate`.

Idempotent and safe to re-run; only blanks are filled.

    uv run python -m scripts.load_kanjidic                  # both phases, all glyphs
    uv run python -m scripts.load_kanjidic --no-translate   # KANJIDIC2 only (no LLM / tokens)
    uv run python -m scripts.load_kanjidic --char 働          # one glyph
    uv run python -m scripts.load_kanjidic --file kanjidic2.xml.gz  # use a local dump (offline)
"""
import argparse
import asyncio
import gzip
import xml.etree.ElementTree as ET
from pathlib import Path

import httpx
from pydantic import BaseModel
from sqlalchemy import select

from app.db.session import dispose_engine, init_engine, session_scope
from app.models import Kanji
from app.providers.llm import LLMProvider
from app.repositories.content_repo import ContentRepo

KANJIDIC2_URL = "http://www.edrdg.org/kanjidic/kanjidic2.xml.gz"


def _dedupe(xs: list[str]) -> list[str]:
    out: list[str] = []
    for x in xs:
        if x and x not in out:
            out.append(x)
    return out


def parse_kanjidic(xml_bytes: bytes) -> dict[str, dict]:
    """char → {on_yomi, kun_yomi, meaning_en, strokes}. Pure — no I/O, unit-tested."""
    root = ET.fromstring(xml_bytes)
    out: dict[str, dict] = {}
    for c in root.findall("character"):
        lit = c.findtext("literal")
        if not lit:
            continue
        on = [r.text for r in c.iter("reading") if r.get("r_type") == "ja_on" and r.text]
        kun = [
            r.text.strip("-").strip()  # drop affix markers; keep okurigana dot
            for r in c.iter("reading")
            if r.get("r_type") == "ja_kun" and r.text
        ]
        meanings = [m.text for m in c.iter("meaning") if m.get("m_lang") is None and m.text]
        sc = c.findtext(".//stroke_count")
        out[lit] = {
            "on_yomi": _dedupe(on),
            "kun_yomi": _dedupe([k for k in kun if k]),
            "meaning_en": meanings[0].strip() if meanings else None,
            "strokes": int(sc) if sc and sc.isdigit() else None,
        }
    return out


async def _load_xml(path: str | None) -> bytes:
    if path:
        data = Path(path).read_bytes()
    else:
        async with httpx.AsyncClient(timeout=60.0) as client:
            data = (await client.get(KANJIDIC2_URL)).content
    return gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data


class _MeaningId(BaseModel):
    char: str
    meaning_id: str


class _MeaningIdBatch(BaseModel):
    items: list[_MeaningId]


async def _translate_meaning_id(pairs: list[tuple[str, str]]) -> dict[str, str]:
    """LLM-translate (char, english) → {char: indonesian gloss}. Structured (ADR-015)."""
    model = LLMProvider.structured(_MeaningIdBatch)
    lines = "\n".join(f"{c}\t{en}" for c, en in pairs)
    prompt = (
        "You translate kanji meanings into Indonesian for a Japanese-learning app.\n"
        "For each input line `kanji<TAB>english`, return a SHORT, natural Indonesian gloss "
        "(1-3 words, no explanation, no English). Return exactly one item per input line, "
        "echoing the kanji unchanged.\n\nInput:\n" + lines
    )
    result = await model.ainvoke(prompt)
    return {it.char: it.meaning_id for it in result.items}


async def main() -> None:
    ap = argparse.ArgumentParser(description="Fill kanji data from KANJIDIC2 (+ meaning_id LLM).")
    ap.add_argument("--file", help="local kanjidic2 xml or .gz (default: download from EDRDG)")
    ap.add_argument("--char", help="only this glyph")
    ap.add_argument("--no-translate", action="store_true", help="skip the meaning_id LLM pass")
    ap.add_argument("--batch", type=int, default=50, help="meaning_id translation batch size")
    args = ap.parse_args()

    table = parse_kanjidic(await _load_xml(args.file))
    print(f"KANJIDIC2: {len(table)} entries loaded")

    init_engine()
    try:
        async with session_scope() as s:
            repo = ContentRepo(s)
            rows = list((await s.execute(select(Kanji))).scalars().all())
            targets = [k for k in rows if not args.char or k.char == args.char]

            filled = 0
            for k in targets:
                e = table.get(k.char)
                if not e:
                    continue
                if await repo.fill_kanji_reference(
                    k.char,
                    on_yomi=e["on_yomi"],
                    kun_yomi=e["kun_yomi"],
                    meaning_en=e["meaning_en"],
                    strokes=e["strokes"],
                ):
                    filled += 1
            await s.commit()
            print(f"phase 1 (KANJIDIC2): filled {filled} glyph(s)")

            if args.no_translate:
                return
            rows = list((await s.execute(select(Kanji))).scalars().all())
            pending = [
                (k.char, k.meaning_en)
                for k in rows
                if k.meaning_en and not k.meaning_id and (not args.char or k.char == args.char)
            ]
            print(f"phase 2 (meaning_id): {len(pending)} glyph(s) to translate")
            translated = 0
            for i in range(0, len(pending), args.batch):
                chunk = pending[i : i + args.batch]
                try:
                    mapping = await _translate_meaning_id(chunk)
                except Exception as exc:  # noqa: BLE001 — keep phase-1 results; report + stop phase 2
                    print(f"  translation batch failed ({exc}); stopping phase 2")
                    break
                for ch, mid in mapping.items():
                    if await repo.fill_kanji_meaning_id(ch, mid):
                        translated += 1
                await s.commit()
            print(f"phase 2 (meaning_id): translated {translated} glyph(s)")
    finally:
        await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())

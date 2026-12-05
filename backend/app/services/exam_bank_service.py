"""Loads the exam bank (spec 005): curated seed + rows from the database, built by `exam_bank`.

The bank changes only when content is ingested or edited, so it is cached in the process for
`_TTL_SECONDS`; a new Cloud Run instance builds it once on its first exam request.
"""
import json
import time
from functools import lru_cache
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.exam_repo import ExamRepo
from app.schemas.exam import CuratedSet, GlossEntry, KanjiRow
from app.services.exam_bank import Bank, build_bank, derive_vocab_items, map_exercise_items
from app.services.exam_notes import notes_context

_SEED = Path(__file__).resolve().parent.parent / "data" / "exam" / "n5_set_a.json"
_GLOSSARY = _SEED.with_name("choice_glossary.json")
_LOOK_ALIKE = _SEED.with_name("look_alike_kanji.json")
_TTL_SECONDS = 600
_cache: dict[str, tuple[float, Bank]] = {}


@lru_cache(maxsize=1)
def load_glossary() -> dict[str, GlossEntry]:
    """Particles and grammar forms explained in both languages (AC-005-19); empty without the file."""
    if not _GLOSSARY.exists():
        return {}
    raw = json.loads(_GLOSSARY.read_text(encoding="utf-8"))
    return {k: GlossEntry.model_validate(v) for k, v in raw["entries"].items()}


def _is_katakana(s: str) -> bool:
    return all("ァ" <= c <= "ヶ" or c == "ー" for c in s)


@lru_cache(maxsize=1)
def load_look_alike_kanji() -> tuple[KanjiRow, ...]:
    """Readings (on・kun) and the kanji's own meaning for every look-alike a 表記 choice can swap
    in (AC-005-19). Written into the repository: the kanji table glosses some kanji from a
    compound (牛 = susu)."""
    raw = json.loads(_LOOK_ALIKE.read_text(encoding="utf-8"))
    rows = []
    for char, v in raw["entries"].items():
        e = GlossEntry.model_validate(v)
        reads = [r for r in (e.reading or "").split("・") if r]
        rows.append(KanjiRow(char=char, on_yomi=tuple(r for r in reads if _is_katakana(r)),
                             kun_yomi=tuple(r for r in reads if not _is_katakana(r)), meaning_id=e.id, meaning_en=e.en))
    return tuple(rows)


@lru_cache(maxsize=1)
def load_curated() -> CuratedSet:
    return CuratedSet.model_validate(json.loads(_SEED.read_text(encoding="utf-8")))


async def get_bank(session: AsyncSession, *, now: float | None = None) -> Bank:
    t = time.monotonic() if now is None else now
    hit = _cache.get("bank")
    if hit and t - hit[0] < _TTL_SECONDS:
        return hit[1]
    repo = ExamRepo(session)
    curated = load_curated()
    vocab = await repo.bank_vocab()
    notes = notes_context(vocab, load_look_alike_kanji(), load_glossary())
    bank = build_bank(
        curated,
        derive_vocab_items(vocab),
        map_exercise_items(await repo.bank_exercises()),
        notes=notes,
    )
    _cache["bank"] = (t, bank)
    return bank

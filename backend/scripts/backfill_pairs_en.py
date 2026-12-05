"""Backfill missing `left_en` on match_pairs exercises (the EN learner reads the left column).

A bilingual `match_pairs` ships each pair as `{ja, romaji, left_id, left_en}`. Older generations
(before the prompt/validation required it) wrote `left_id` only, so EN mode fell back to the
Indonesian gloss. This fills `left_en` IN PLACE — preserving the exercise (incl. manually `edited`
items that a chapter rebuild deliberately keeps) instead of regenerating it.

Resolution order per pair: our own `vocab.gloss_en` (by surface or reading) first; whatever's left
goes to ONE batched LLM call (Indonesian `left_id` -> short English gloss, doc 21's JMdict/LLM
fill). Idempotent — only ever fills an empty `left_en`, never overwrites.

    uv run python -m scripts.backfill_pairs_en                 # all chapters
    uv run python -m scripts.backfill_pairs_en --chapter <id>  # one chapter
    uv run python -m scripts.backfill_pairs_en --dry-run       # report, write nothing
    uv run python -m scripts.backfill_pairs_en --no-llm        # vocab only; list gaps
"""
import argparse
import asyncio
import uuid

from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.orm.attributes import flag_modified

from app.db.session import dispose_engine, init_engine, session_scope
from app.models import Exercise
from app.models.content import Vocab


class _Gloss(BaseModel):
    ja: str
    left_en: str


class _GlossOut(BaseModel):
    items: list[_Gloss]


def _needs_en(content: dict) -> bool:
    pairs = content.get("pairs")
    return isinstance(pairs, list) and any(
        isinstance(p, dict) and p.get("left_id") and not p.get("left_en") for p in pairs
    )


async def _vocab_en(session, surfaces: set[str]) -> dict[str, str]:
    """Map each ja surface -> gloss_en from our vocab table (match on surface OR reading)."""
    if not surfaces:
        return {}
    rows = (
        await session.execute(
            select(Vocab.surface, Vocab.reading, Vocab.gloss_en).where(
                Vocab.gloss_en.is_not(None),
                or_(Vocab.surface.in_(surfaces), Vocab.reading.in_(surfaces)),
            )
        )
    ).all()
    out: dict[str, str] = {}
    for surface, reading, gloss_en in rows:
        for key in (surface, reading):
            if key in surfaces and key not in out and gloss_en:
                out[key] = gloss_en
    return out


async def _llm_en(gaps: list[tuple[str, str]]) -> dict[str, str]:
    """One structured call: translate the Indonesian gloss to a short English one, keyed by ja."""
    from app.providers.llm import LLMProvider

    lines = "\n".join(f"- ja={ja} | id={left_id}" for ja, left_id in gaps)
    prompt = (
        "Give a SHORT English gloss (1-4 words, no article unless natural) for each Japanese word. "
        "Use the Indonesian meaning as the reference. Return one item per input line.\n\n" + lines
    )
    out: _GlossOut = await LLMProvider.structured(_GlossOut).ainvoke(prompt)
    return {it.ja: it.left_en.strip() for it in out.items if it.ja and it.left_en.strip()}


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chapter", help="only this chapter id")
    ap.add_argument("--dry-run", action="store_true", help="report, write nothing")
    ap.add_argument("--no-llm", action="store_true", help="vocab only; print the gaps instead")
    args = ap.parse_args()

    init_engine()
    try:
        async with session_scope() as session:
            stmt = select(Exercise).where(
                Exercise.type == "match_pairs", Exercise.status == "active"
            )
            if args.chapter:
                stmt = stmt.where(Exercise.chapter_id == uuid.UUID(args.chapter))
            exercises = [e for e in (await session.execute(stmt)).scalars() if _needs_en(e.content or {})]
            print(f"→ {len(exercises)} match_pairs need left_en")
            if not exercises:
                return

            # gather every ja that still needs a gloss
            need: set[str] = set()
            for e in exercises:
                for p in e.content["pairs"]:
                    if isinstance(p, dict) and p.get("left_id") and not p.get("left_en") and p.get("ja"):
                        need.add(str(p["ja"]))

            en = await _vocab_en(session, need)
            print(f"  vocab covered {len(en)}/{len(need)}")
            gaps = sorted(need - set(en))
            if gaps and not args.no_llm:
                # need the Indonesian gloss as the LLM reference — pull one left_id per gap ja
                id_for: dict[str, str] = {}
                for e in exercises:
                    for p in e.content["pairs"]:
                        ja = str(p.get("ja") or "")
                        if ja in gaps and ja not in id_for and p.get("left_id"):
                            id_for[ja] = str(p["left_id"])
                llm = await _llm_en([(ja, id_for.get(ja, ja)) for ja in gaps])
                en.update(llm)
                print(f"  llm filled {len(llm)}/{len(gaps)} gaps")
            elif gaps:
                print(f"  gaps (no vocab, --no-llm): {', '.join(gaps)}")

            filled = exercises_touched = 0
            for e in exercises:
                changed = False
                for p in e.content["pairs"]:
                    if not (isinstance(p, dict) and p.get("left_id") and not p.get("left_en")):
                        continue
                    gloss = en.get(str(p.get("ja") or ""))
                    if gloss:
                        p["left_en"] = gloss
                        filled += 1
                        changed = True
                if changed:
                    exercises_touched += 1
                    flag_modified(e, "content")
            print(f"  filled {filled} pairs across {exercises_touched} exercises"
                  f"{' (dry-run, rolled back)' if args.dry_run else ''}")
            if args.dry_run:
                await session.rollback()
            else:
                await session.commit()
    finally:
        await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())

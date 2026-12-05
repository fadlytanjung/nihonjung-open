"""Repair `vocab.gloss_en` rows that hold Indonesian text (spec 001, plan risk 1).

How they got there: until prompt `kanji_explain_v5`, an *English* kanji lesson could copy the
Indonesian material gloss, and `ContentRepo.add_explain_examples` stored whatever came back in
the column for the lesson's language. Only rows the explain feature wrote (`source_id IS NULL`)
or rows whose English gloss is a copy of the Indonesian one are looked at.

For a row the model classifies as Indonesian:
    gloss_id := the Indonesian text, if gloss_id was empty
    gloss_en := a proper English gloss
Rows classified `en` or `same` are left exactly as they are.

Two steps, so what is written is exactly what a person read:
    uv run python -m scripts.repair_explain_glosses --plan data/repair-backups/plan.json
        asks the model, prints the plan, saves it, writes nothing to the database
    uv run python -m scripts.repair_explain_glosses --apply --plan data/repair-backups/plan.json
        applies that saved plan without calling the model. A row is skipped if its glosses
        changed since the plan was made. The plan file holds the "before" values: it is the backup.
"""
import argparse
import asyncio
import json
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select, update

from app.db.session import dispose_engine, init_engine, session_scope
from app.models import Vocab
from app.prompts import render
from app.providers.llm import LLMProvider

BATCH = 40


class RepairItem(BaseModel):
    n: int
    lang: Literal["id", "en", "same"]
    en: str = ""


class RepairBatch(BaseModel):
    items: list[RepairItem] = Field(default_factory=list)


def plan_change(row: dict, item: RepairItem) -> dict | None:
    """The new column values for one row, or None to leave it alone. Pure — unit-tested."""
    old_en = (row["gloss_en"] or "").strip()
    new_en = item.en.strip()
    if item.lang != "id" or not new_en or new_en.lower() == old_en.lower():
        return None
    return {"gloss_id": (row["gloss_id"] or "").strip() or old_en, "gloss_en": new_en}


async def _classify(rows: list[dict]) -> dict[int, RepairItem]:
    model = LLMProvider.structured(RepairBatch)
    out: dict[int, RepairItem] = {}
    for start in range(0, len(rows), BATCH):
        chunk = rows[start : start + BATCH]
        payload = [
            {"n": start + i, "word": r["surface"], "reading": r["reading"], "gloss": r["gloss_en"]}
            for i, r in enumerate(chunk)
        ]
        batch = await model.ainvoke(
            render("gloss_repair", rows_json=json.dumps(payload, ensure_ascii=False))
        )
        for item in batch.items:
            if start <= item.n < start + len(chunk):  # ignore indexes the model made up
                out[item.n] = item
    return out


async def _make_plan(plan_path: Path) -> None:
    async with session_scope() as s:
        q = select(Vocab.id, Vocab.surface, Vocab.reading, Vocab.gloss_id, Vocab.gloss_en).where(
            func.coalesce(Vocab.gloss_en, "") != "",
            or_(
                Vocab.source_id.is_(None),
                func.lower(func.trim(Vocab.gloss_en)) == func.lower(func.trim(Vocab.gloss_id)),
            ),
        ).order_by(Vocab.surface, Vocab.reading)
        rows = [dict(r._mapping) for r in (await s.execute(q)).all()]
        await s.rollback()
    print(f"candidate rows: {len(rows)}")
    verdicts = await _classify(rows)
    print(f"classified: {len(verdicts)} (unclassified rows are left alone)")
    plan = []
    for n, row in enumerate(rows):
        item = verdicts.get(n)
        new = plan_change(row, item) if item else None
        if new:
            before = {k: row[k] for k in ("surface", "reading", "gloss_id", "gloss_en")}
            plan.append({"id": str(row["id"]), "before": before, "after": new})
            print(
                f"  {row['surface']} ({row['reading']}): en {row['gloss_en']!r} -> {new['gloss_en']!r}"
                + ("" if (row["gloss_id"] or "").strip() else f"; id := {new['gloss_id']!r}")
            )
    plan_path.parent.mkdir(parents=True, exist_ok=True)
    made = datetime.now(UTC).isoformat()
    plan_path.write_text(
        json.dumps({"made_at": made, "changes": plan}, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(f"rows to change: {len(plan)} of {len(rows)}")
    print(f"plan saved: {plan_path} — nothing written to the database.")


async def _apply_plan(plan_path: Path) -> None:
    changes = json.loads(plan_path.read_text(encoding="utf-8"))["changes"]
    applied = skipped = 0
    async with session_scope() as s:
        for c in changes:
            before = c["before"]
            # Only touch a row that still looks the way it did when the plan was reviewed.
            unchanged = [Vocab.gloss_en == before["gloss_en"]]
            unchanged.append(
                Vocab.gloss_id.is_(None) if before["gloss_id"] is None else Vocab.gloss_id == before["gloss_id"]
            )
            res = await s.execute(
                update(Vocab).where(Vocab.id == uuid.UUID(c["id"]), *unchanged).values(**c["after"])
            )
            if res.rowcount:
                applied += 1
            else:
                skipped += 1
                print(f"  skipped (changed since the plan): {before['surface']}")
    print(f"applied {applied} updates, skipped {skipped}. Backup = the plan file: {plan_path}")


async def _run(apply: bool, plan: str) -> None:
    init_engine()
    try:
        if apply:
            await _apply_plan(Path(plan))
        else:
            await _make_plan(Path(plan))
    finally:
        await dispose_engine()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--plan", default="data/repair-backups/vocab-gloss-plan.json", help="plan file to write, or to apply")
    p.add_argument("--apply", action="store_true", help="apply the saved plan (default: make a plan)")
    a = p.parse_args()
    asyncio.run(_run(a.apply, a.plan))

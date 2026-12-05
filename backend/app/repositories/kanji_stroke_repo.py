"""Read/write the owned kanji stroke-order catalog (doc 45)."""
from __future__ import annotations

from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import KanjiStroke


class KanjiStrokeRepo:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get(self, char: str) -> KanjiStroke | None:
        return await self.session.get(KanjiStroke, char)

    async def upsert(self, char: str, data: dict, *, source: str) -> None:
        """Insert/replace one glyph's stroke data. Accepts either hanzi-writer's `radStrokes`
        key or our `rad_strokes`; both `strokes` and `medians` are required."""
        rad = data.get("radStrokes", data.get("rad_strokes"))
        stmt = (
            pg_insert(KanjiStroke)
            .values(
                char=char,
                strokes=data["strokes"],
                medians=data["medians"],
                rad_strokes=rad,
                source=source,
            )
            .on_conflict_do_update(
                index_elements=["char"],
                set_={
                    "strokes": data["strokes"],
                    "medians": data["medians"],
                    "rad_strokes": rad,
                    "source": source,
                    "updated_at": func.now(),
                },
            )
        )
        await self.session.execute(stmt)

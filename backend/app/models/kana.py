"""ORM for the kana master table (hiragana + katakana). Read-mostly reference data seeded by
`scripts/seed_kana.py`; not per-user, not touched by ingestion."""
from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Kana(Base):
    __tablename__ = "kana"

    char: Mapped[str] = mapped_column(String, primary_key=True)   # あ / ア / きゃ
    kind: Mapped[str] = mapped_column(String)                     # 'hiragana' | 'katakana'
    romaji: Mapped[str] = mapped_column(String)                   # Hepburn
    row: Mapped[str] = mapped_column(String)                      # gojūon row label
    type: Mapped[str] = mapped_column(String)                     # gojuon|dakuten|handakuten|yoon
    sort_order: Mapped[int] = mapped_column(Integer)

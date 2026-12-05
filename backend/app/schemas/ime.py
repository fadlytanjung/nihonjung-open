"""Typing-bar candidate DTOs (api-contract §7.2, spec 003)."""
from pydantic import BaseModel, Field


class ImeCandidate(BaseModel):
    surface: str  # what replaces the typed kana, e.g. 学生
    reading: str  # the hiragana it stands for, e.g. がくせい
    replace: int  # how many trailing characters of the query the surface replaces


class ImeCandidatesOut(BaseModel):
    items: list[ImeCandidate] = Field(default_factory=list)

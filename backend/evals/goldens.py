"""The eval dataset as typed objects — docs/15-testing.md §4.

`load()` needs no key and no network, so the gated suite can check that the dataset is
well-formed (`tests/evals/test_dataset_valid.py`). An eval suite that only validates itself
when someone has credentials is one that breaks silently.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import yaml

DATASET = Path(__file__).parent / "datasets" / "kanji_explain.yaml"

Lang = Literal["id", "en"]


@dataclass(frozen=True)
class Compound:
    surface: str
    reading: str
    gloss_id: str | None = None
    gloss_en: str | None = None
    lesson: int | None = None


@dataclass(frozen=True)
class KanjiFacts:
    """One kanji exactly as the content library would hand it to the service."""

    char: str
    on_yomi: tuple[str, ...]
    kun_yomi: tuple[str, ...]
    meaning_id: str | None
    meaning_en: str | None
    strokes: int | None
    mnemonic: str | None
    compounds: tuple[Compound, ...] = ()


@dataclass(frozen=True)
class Rubric:
    criteria: str
    threshold: float = 0.7


@dataclass(frozen=True)
class Golden:
    facts: KanjiFacts
    ui_lang: Lang
    rubric: Rubric = field(compare=False, default=Rubric(""))

    @property
    def name(self) -> str:
        return f"{self.facts.char}-{self.ui_lang}"


def load(path: Path = DATASET) -> list[Golden]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    rubric = Rubric(
        criteria=" ".join(raw["rubric"]["criteria"].split()),
        threshold=float(raw["rubric"]["threshold"]),
    )
    out: list[Golden] = []
    for case in raw["cases"]:
        facts = KanjiFacts(
            char=case["char"],
            on_yomi=tuple(case.get("on_yomi") or ()),
            kun_yomi=tuple(case.get("kun_yomi") or ()),
            meaning_id=case.get("meaning_id") or None,
            meaning_en=case.get("meaning_en") or None,
            strokes=case.get("strokes"),
            mnemonic=case.get("mnemonic") or None,
            compounds=tuple(Compound(**c) for c in case.get("compounds") or ()),
        )
        for lang in case["langs"]:
            if lang not in ("id", "en"):
                raise ValueError(f"{facts.char}: unsupported ui_lang {lang!r}")
            out.append(Golden(facts=facts, ui_lang=lang, rubric=rubric))
    names = [g.name for g in out]
    if len(names) != len(set(names)):
        raise ValueError("duplicate case in kanji_explain.yaml")
    return out

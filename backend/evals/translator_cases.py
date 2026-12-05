"""The translator eval dataset as typed objects (no key, no network — validated by the gated
suite in `tests/evals/`)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from evals.goldens import Rubric

DATASET = Path(__file__).parent / "datasets" / "translator.yaml"
LANGS = ("ja", "id", "en")


@dataclass(frozen=True)
class Expect:
    contains: tuple[tuple[str, ...], ...] = ()
    not_contains: tuple[str, ...] = ()
    register: str | None = None  # polite | casual — Japanese output only


@dataclass(frozen=True)
class TranslatorCase:
    name: str
    source: str
    target: str
    text: str
    reference: str
    context: tuple[dict, ...] = ()
    expect: Expect = Expect()
    rubric: Rubric = field(compare=False, default=Rubric(""))


def load(path: Path = DATASET) -> list[TranslatorCase]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    rubric = Rubric(" ".join(raw["rubric"]["criteria"].split()), float(raw["rubric"]["threshold"]))
    out: list[TranslatorCase] = []
    for c in raw["cases"]:
        e = c.get("expect") or {}
        case = TranslatorCase(
            name=c["name"],
            source=c["source"],
            target=c["target"],
            text=c["text"],
            reference=c["reference"],
            context=tuple(c.get("context") or ()),
            expect=Expect(
                contains=tuple(tuple(str(x) for x in g) for g in e.get("contains") or ()),
                not_contains=tuple(str(x) for x in e.get("not_contains") or ()),
                register=e.get("register"),
            ),
            rubric=rubric,
        )
        if case.source not in LANGS or case.target not in LANGS or case.source == case.target:
            raise ValueError(f"{case.name}: bad direction {case.source}->{case.target}")
        if (case.source == "ja") == (case.target == "ja"):
            raise ValueError(f"{case.name}: exactly one side must be Japanese")
        if case.expect.register and case.target != "ja":
            raise ValueError(f"{case.name}: register applies to Japanese output only")
        out.append(case)
    names = [c.name for c in out]
    if len(names) != len(set(names)):
        raise ValueError("duplicate case name in translator.yaml")
    return out

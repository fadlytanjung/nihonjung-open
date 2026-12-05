"""Candidates for the typing bar (spec 003): the kanji/katakana words from our library that the
kana a learner just typed can stand for. DB-only — never a model call, never metered.

Two pure functions do the thinking (`tests/lessons/test_ime_service.py`): `lookup_keys` says
which readings to look up, `rank` turns library rows into ordered candidates.
"""
import re
from dataclasses import dataclass

from app.repositories.content_repo import ContentRepo
from app.schemas.ime import ImeCandidate, ImeCandidatesOut
from app.utils.japanese import to_hiragana, to_katakana

MAX_QUERY = 24
MAX_CANDIDATES = 8
MIN_SUFFIX = 2  # a one-kana suffix matches half the dictionary
MIN_PREFIX = 2
MIN_TAIL_PREFIX = 3
MAX_PREFIX = 6  # longest tail tried as the start of a longer reading
MAX_SHORTER = 3  # candidates from a shorter suffix than the longest match

_MARKS = re.compile(r"[.\-‐‑–—〜～~・·\s　]")
_KANA_ONLY = re.compile(r"^[ぁ-ゖァ-ヺー]+$")


@dataclass(frozen=True)
class ImeRow:
    surface: str
    reading: str


def _clean(text: str) -> str:
    """Typed kana and library readings in one comparable form: hiragana, no dictionary marks."""
    return to_hiragana(_MARKS.sub("", text or ""))


def lookup_keys(q: str) -> list[str]:
    """Every suffix of the typed kana worth looking up, longest first."""
    kana = _clean(q)[-MAX_QUERY:]
    if not kana:
        return []
    if len(kana) < MIN_SUFFIX:
        return [kana]
    return [kana[i:] for i in range(len(kana) - MIN_SUFFIX + 1)]


def completion_prefixes(q: str) -> list[str]:
    """Tails of the typed kana a longer reading may start with, longest first. The whole query
    counts from two kana; a tail inside a longer run needs three, or it matches everything."""
    kana = _clean(q)[-MAX_QUERY:]
    tails = [kana[i:] for i in range(max(0, len(kana) - MAX_PREFIX), len(kana))]
    return [t for t in tails if len(t) >= (MIN_PREFIX if t == kana else MIN_TAIL_PREFIX)]


def rank(q: str, rows: list[ImeRow], *, prefix_rows: list[ImeRow]) -> list[ImeCandidate]:
    """Exact suffix matches (longest reading first), then completions of the whole query."""
    keys = set(lookup_keys(q))
    out: list[ImeCandidate] = []
    seen: set[str] = set()

    def add(row: ImeRow, replace: int) -> None:
        surface = _MARKS.sub("", row.surface)
        if not surface or surface in seen or _KANA_ONLY.match(surface):
            return  # already offered, or pure kana — nothing to convert
        seen.add(surface)
        out.append(ImeCandidate(surface=surface, reading=_clean(row.reading), replace=replace))

    exact = sorted(
        (r for r in rows if _clean(r.reading) in keys), key=lambda r: -len(_clean(r.reading))
    )
    longest = len(_clean(exact[0].reading)) if exact else 0
    shorter = 0
    for row in exact:
        n = len(_clean(row.reading))
        if n < longest:
            # The longest reading is what was most likely typed (がくせい → 学生); shorter tails
            # (せい → 星, 正 …) are kept to a few so they do not crowd it out.
            if shorter >= MAX_SHORTER:
                continue
            before = len(out)
            add(row, n)
            shorter += len(out) - before
        else:
            add(row, n)
    # Completions: a library reading that *starts with* the tail of what was typed
    # (わたしはがくせ → 学生). The longest tail wins, so がくせ beats くせ.
    tails = completion_prefixes(q)
    scored: list[tuple[int, ImeRow]] = []
    for row in prefix_rows:
        reading = _clean(row.reading)
        hit = next((t for t in tails if reading.startswith(t) and reading != t), None)
        if hit:
            scored.append((len(hit), row))
    for n, row in sorted(scored, key=lambda x: (-x[0], len(_clean(x[1].reading)))):
        add(row, n)
    return out[:MAX_CANDIDATES]


class ImeService:
    def __init__(self, content: ContentRepo):
        self.content = content

    async def candidates(self, q: str) -> ImeCandidatesOut:
        keys = lookup_keys(q)
        if not keys:
            return ImeCandidatesOut(items=[])
        # Library readings are hiragana (kun, vocab) or katakana (on): look up both spellings.
        spellings = keys + [to_katakana(k) for k in keys]
        rows, prefix_rows = await self.content.ime_rows(spellings, completion_prefixes(q))
        return ImeCandidatesOut(
            items=rank(
                q,
                [ImeRow(s, r) for s, r in rows],
                prefix_rows=[ImeRow(s, r) for s, r in prefix_rows],
            )
        )

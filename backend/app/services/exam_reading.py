"""Readings for review (spec 005, AC-005-15): furigana markup and romaji, built by code. Pure.

Markup: `{漢字|かんじ}` puts a reading over a kanji run; `[[…]]` (an underlined target) is kept as
is. Readings come from data the item already has — a vocab row's `reading`, an exercise's
`token_romaji` turned back into kana — never from a guess: the kana inside a word anchor the
reading of its kanji runs, and a word whose kana do not line up gets the reading over the whole
word rather than a wrong split.
"""
from __future__ import annotations

import re
from collections.abc import Sequence

from app.schemas.exam import JaText
from app.utils.japanese import to_hiragana
from app.utils.kana import kana_to_romaji, romaji_to_hiragana

RUBY = re.compile(r"\{([^{}|]+)\|([^{}|]+)\}")
_KANJI = re.compile(r"[㐀-䶿一-鿿々]")
_KANA = re.compile(r"[ぁ-ゖァ-ヺー]")
_DIGIT = re.compile(r"[0-9０-９]")
# kana written one way and read another (particles), and the katakana long-vowel mark
_SOUNDS = {"は": "[はわ]", "へ": "[へえ]", "を": "[をお]", "ー": "[ぁ-ゖー]"}
BLANK = "（　　）"


def plain(markup: str) -> str:
    """The text a markup stands for (readings removed, `[[…]]` kept)."""
    return RUBY.sub(r"\1", markup)


def bare_kanji(markup: str) -> set[str]:
    """Kanji in `markup` that carry no reading."""
    return set(_KANJI.findall(RUBY.sub("", markup)))


def has_kanji(text: str) -> bool:
    return bool(_KANJI.search(text))


def _runs(surface: str) -> list[tuple[str, str]]:
    """Split into runs: `k` kana, `j` kanji with any digits next to them, `o` anything else."""
    runs: list[tuple[str, str]] = []
    for ch in surface:
        kind = "k" if _KANA.match(ch) else "j" if _KANJI.match(ch) or _DIGIT.match(ch) else "o"
        if runs and runs[-1][0] == kind:
            runs[-1] = (kind, runs[-1][1] + ch)
        else:
            runs.append((kind, ch))
    return runs


def align(surface: str, reading: str) -> str:
    """Markup for one word: its kanji runs carry the matching part of `reading` (kana)."""
    if not has_kanji(surface):
        return surface
    hira = to_hiragana(reading).replace(" ", "").replace("　", "")
    runs = _runs(surface)
    parts = []
    for kind, text in runs:
        if kind == "k":
            parts.append("".join(_SOUNDS.get(c, re.escape(c)) for c in to_hiragana(text)))
        elif kind == "j":
            parts.append("(.+?)")
        else:
            parts.append(f"(?:{re.escape(text)})?")
    m = re.fullmatch("".join(parts), hira)
    if m is None:
        return "{" + surface + "|" + hira + "}"
    groups = iter(m.groups())
    out = []
    for kind, text in runs:
        if kind != "j":
            out.append(text)
            continue
        r = next(groups)
        out.append("{" + text + "|" + r + "}" if has_kanji(text) else text)
    return "".join(out)


def mark(markup: str, underline: bool) -> str:
    return f"[[{markup}]]" if underline else markup


def word(surface: str, reading: str, *, underline: bool = False) -> JaText:
    """A vocab word with its reading (a kana-only word is shown as is)."""
    return JaText(ruby=mark(align(surface, reading), underline), romaji=kana_to_romaji(reading))


def kana_only(text: str, *, underline: bool = False, particle: bool = False) -> JaText | None:
    """Kana text needs no ruby, only romaji; None when it has kanji (no reading to give)."""
    if has_kanji(text):
        return None
    return JaText(ruby=mark(text, underline), romaji=kana_to_romaji(text, particle=particle))


# ── exercises: tokens + token_romaji ─────────────────────────────────────────────────────────
def token_readings(tokens: Sequence[str], token_romaji: Sequence[str]) -> list[JaText | None]:
    """Each token's markup and romaji. A token with kanji whose romaji is missing or not
    romanised Japanese gets None (no reading is better than a wrong one)."""
    out: list[JaText | None] = []
    for k, tok in enumerate(tokens):
        rom = str(token_romaji[k]).strip() if k < len(token_romaji) and token_romaji[k] else ""
        if not has_kanji(tok):
            out.append(JaText(ruby=tok, romaji=rom.replace("-", " ") or kana_to_romaji(tok, particle=True)))
            continue
        kana = romaji_to_hiragana(rom) if rom else None
        out.append(JaText(ruby=align(tok, kana), romaji=rom.replace("-", " ")) if kana else None)
    return out


def spell(ja: str, tokens: Sequence[str], marks: Sequence[str], *, blank: int | None = None) -> str | None:
    """`ja` with each token replaced by its markup (the blank one by （　　）), keeping the
    sentence's own spacing; None when the tokens do not spell `ja` in order."""
    pos, out = 0, []
    for k, tok in enumerate(tokens):
        at = ja.find(tok, pos)
        if at < 0:
            return None
        out.append(ja[pos:at])
        out.append(BLANK if k == blank else marks[k])
        pos = at + len(tok)
    out.append(ja[pos:])
    return "".join(out)


def sentence_romaji(readings: Sequence[JaText | None]) -> str | None:
    """The romaji of the whole sentence, word by word; None when a word has no reading."""
    if any(r is None or not r.romaji for r in readings):
        return None
    return " ".join(r.romaji for r in readings if r and r.romaji and r.romaji.strip(" 。、.,"))

"""Script detection for Japanese text — pure, dependency-free Unicode-range checks.

Kanji are a fixed Unicode block, so we detect them ourselves from the parsed material text;
the parser never needs a "kanji or not" feature. We scope to CJK Unified Ideographs (the common
block) plus Extension A — which more than covers N5/N4 — and deliberately exclude kana, the
iteration mark 々 (U+3005), and punctuation.
"""
import re

# CJK Unified Ideographs (U+4E00–U+9FFF) + Extension A (U+3400–U+4DBF).
_KANJI_RE = re.compile(r"[㐀-䶿一-鿿]")
_HIRAGANA_RE = re.compile(r"[ぁ-ゖ]")
_KATAKANA_RE = re.compile(r"[ァ-ヺ]")


def is_kanji(ch: str) -> bool:
    return bool(_KANJI_RE.match(ch))


def has_japanese(text: str) -> bool:
    return bool(_KANJI_RE.search(text) or _HIRAGANA_RE.search(text) or _KATAKANA_RE.search(text))


def extract_kanji(text: str) -> set[str]:
    """The distinct kanji characters present in `text`."""
    return set(_KANJI_RE.findall(text))


def kanji_counts(texts: list[str]) -> dict[str, int]:
    """char -> number of occurrences across all `texts` (lets callers rank by frequency)."""
    counts: dict[str, int] = {}
    for t in texts:
        for ch in _KANJI_RE.findall(t or ""):
            counts[ch] = counts.get(ch, 0) + 1
    return counts


# Punctuation/separators to drop before comparison. STT appends sentence marks ("いま。") and
# adds commas/spaces that would otherwise fail an exact match. The long-vowel mark ー is kept —
# it's meaningful in a reading (コーヒー), not punctuation.
_DROP_CHARS = frozenset(" 　\t\n・·。、，．！？!?,.…〜～「」『』（）()【】［］")


def to_hiragana(text: str) -> str:
    """Convert any katakana to hiragana, leaving everything else untouched."""
    return "".join(
        chr(ord(ch) - 0x60) if 0x30A1 <= ord(ch) <= 0x30F6 else ch for ch in text or ""
    )


def to_katakana(text: str) -> str:
    """Convert any hiragana to katakana, leaving everything else untouched."""
    return "".join(
        chr(ord(ch) + 0x60) if 0x3041 <= ord(ch) <= 0x3096 else ch for ch in text or ""
    )


# Topic/direction particles read phonetically: は→「わ」, へ→「え」. We only convert one that sits at
# end-of-clause or before whitespace/punctuation (a clear particle position), so word-internal は
# (はい, はな) and mid-word は are left alone — and greetings like こんばんは。correctly become "wa".
# This is a heuristic for TTS pronunciation; full coverage would need a POS tagger (fugashi).
_SPOKEN_PARTICLE_RE = re.compile(r"(?<=.)([はへ])(?=[\s。、．，！？!?,.…〜～」』）)】］]|$)")
_SPOKEN_MAP = {"は": "わ", "へ": "え"}


def to_spoken(text: str) -> str:
    """Phonetic normalization for TTS only (never for display): fix the particle は/へ so a learner
    hears 'onamae wa', not 'onamae ha'. Conservative — see `_SPOKEN_PARTICLE_RE`."""
    return _SPOKEN_PARTICLE_RE.sub(lambda m: _SPOKEN_MAP[m.group(1)], text or "")


def normalize_reading(text: str) -> str:
    """Normalize a reading for comparison (katakana→hiragana, drop spaces/punctuation)."""
    out: list[str] = []
    for ch in (text or "").strip():
        code = ord(ch)
        # Katakana → Hiragana
        if 0x30A1 <= code <= 0x30F6:
            out.append(chr(code - 0x60))
        elif ch not in _DROP_CHARS:
            out.append(ch)
    return "".join(out).lower()


# Dictionary notation that is not part of the sound: the okurigana dot (まる.い), affix hyphens
# (ひと-), wave dashes and the middle dot between alternatives.
_READING_MARKS = re.compile(r"[.\-‐‑–—〜～・·]")


def speakable_reading(text: str) -> str:
    """A reading as it should be sent to TTS (spec 001, AC-001-14): notation marks removed,
    whitespace collapsed. Returns "" when nothing Japanese is left to say, so the caller can
    reject the request before it is synthesized or metered."""
    cleaned = " ".join(_READING_MARKS.sub("", text or "").split())
    return cleaned if has_japanese(cleaned) else ""

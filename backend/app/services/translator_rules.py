"""Deterministic checks on a translation before it is recorded or spoken (spec 002, doc 34 §4).

The translator's output is read aloud to another person, so "is this usable?" is decided by
code, not left to the model: something must have come back, it must not be the utterance echoed,
and it must be in the target language's script. Pure functions, shared with the eval metrics.
"""
import re
import unicodedata

from app.utils.japanese import has_japanese

_JAPANESE = re.compile(r"[ぁ-ゖァ-ヺ一-鿿]")


def _fold(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text or "").lower().split())


def check_translation(text: str, translated: str | None, *, source: str, target: str) -> list[str]:
    """What is wrong with `translated`, in words the model can act on. Empty → use it."""
    out = (translated or "").strip()
    if not out:
        return ["the reply contained no translation"]
    problems: list[str] = []
    if _fold(out) == _fold(text):
        problems.append(f"the utterance was repeated instead of translated into '{target}'")
    if target == "ja":
        if not has_japanese(out):
            problems.append("the translation must be written in Japanese")
    elif _JAPANESE.search(out):
        problems.append(f"the translation must be entirely in '{target}', with no Japanese script")
    return problems


def clean_romaji(romaji: str | None, target: str) -> str | None:
    """Romaji accompanies Japanese output only, and is Latin text or nothing."""
    r = (romaji or "").strip()
    if target != "ja" or not r or _JAPANESE.search(r):
        return None
    return r

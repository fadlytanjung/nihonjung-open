"""Tell Indonesian from English in short learner-facing prose — deterministic, no model.

Used where "is this text in the learner's language?" must be a fact rather than an opinion:
the kanji-explain output guard (spec 001) and the eval metrics. It counts function words, which
are frequent and almost disjoint between the two languages, and answers `None` when the text is
too short or too balanced to call. Japanese and parenthesised romaji are ignored.
"""
import re

_ID = frozenset(
    "yang dan di ke dari untuk dengan ini itu adalah atau pada dalam tidak juga karena saat "
    "ketika seperti akan bisa dapat sebagai oleh kita kamu anda saya mereka sudah belum lebih "
    "sangat hanya jika kalau maka agar supaya bahwa ada bukan banyak sebuah seorang berarti "
    "digunakan dibaca bacaan kata arti contoh misalnya artinya biasanya sering harus perlu "
    "ingat bayangkan seperti menjadi memiliki merupakan dipakai lain setiap apa bagaimana".split()
)
_EN = frozenset(
    "the and of to in is are was for with this that it as or on by an be from when which you "
    "your we they not also because like will can used use reading read word words means meaning "
    "example usually often should must remember imagine has have its into than then there their "
    "these those each what how while where most such only more very if so but at a".split()
)
_WORD = re.compile(r"[a-zA-Z']+")
_ROMAJI_PAREN = re.compile(r"[（(][^）)]*[）)]")


def lang_scores(text: str) -> tuple[int, int]:
    """(indonesian_hits, english_hits) over the function words in `text`."""
    words = [w.lower() for w in _WORD.findall(_ROMAJI_PAREN.sub(" ", text or ""))]
    return sum(w in _ID for w in words), sum(w in _EN for w in words)


def detect_lang(text: str, *, min_hits: int = 2) -> str | None:
    """`"id"`, `"en"`, or `None` when there is not enough evidence to call it."""
    n_id, n_en = lang_scores(text)
    if max(n_id, n_en) < min_hits or n_id == n_en:
        return None
    # A clear majority, so one borrowed word does not flip the verdict.
    if n_id >= 2 * n_en:
        return "id"
    if n_en >= 2 * n_id:
        return "en"
    return None


_SENTENCE = re.compile(r"(?<=[.!?。])\s+")


def foreign_sentences(text: str, expected: str) -> list[str]:
    """Sentences of `text` that are clearly in the *other* language than `expected`."""
    other = "en" if expected == "id" else "id"
    return [s.strip() for s in _SENTENCE.split(text or "") if detect_lang(s) == other]

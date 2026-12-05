"""Indonesian vs English detection — spec 001, AC-001-3. Deterministic, so it can gate."""
import pytest

from app.utils.lang_detect import detect_lang, foreign_sentences


@pytest.mark.parametrize(
    ("text", "lang"),
    [
        ("Seorang anak menangis karena mendapatkan hasil tidak lulus atau tidak memenuhi syarat.", "id"),
        ("Bayangkan sebuah tangan yang menunjuk ke kanan saat kamu melambai.", "id"),
        ("Imagine a person standing tall with their two legs spread out for balance.", "en"),
        ("The reading is used when the kanji stands alone or with okurigana.", "en"),
    ],
)
def test_ac001_3_clear_prose_is_identified(text, lang):
    assert detect_lang(text) == lang


@pytest.mark.parametrize("text", ["", "Populer", "Yen", "右手 みぎて", "👉 Kanan", "ひと (hito)"])
def test_ac001_3_too_little_evidence_is_unknown_never_a_guess(text):
    assert detect_lang(text) is None


def test_ac001_3_japanese_and_romaji_in_parentheses_do_not_count():
    text = "Bacaan 「て (the)」 dipakai saat kanji ini berdiri sendiri, dan 「しゅ (and)」 pada kata majemuk."
    assert detect_lang(text) == "id"


def test_ac001_3_a_short_gloss_can_be_called_with_one_hit():
    assert detect_lang("Saya belajar sendirian.", min_hits=1) == "id"
    assert detect_lang("I study alone.", min_hits=1) is None  # no function word: unknown, not wrong


def test_ac001_3_foreign_sentences_are_listed():
    mixed = "Seorang anak menangis karena tidak lulus. This kanji captures the feeling of not passing."
    assert foreign_sentences(mixed, "en") == ["Seorang anak menangis karena tidak lulus."]
    assert foreign_sentences(mixed, "id") == ["This kanji captures the feeling of not passing."]

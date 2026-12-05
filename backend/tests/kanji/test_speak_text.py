"""`/kanji/{char}/speak` input rule — spec 001, AC-001-14."""
import pytest

from app.utils.japanese import speakable_reading


@pytest.mark.parametrize(
    ("raw", "spoken"),
    [
        ("まる.い", "まるい"),
        ("ひと-", "ひと"),
        ("-にん", "にん"),
        ("あと・のち", "あとのち"),
        ("  うかがいます ", "うかがいます"),
        ("ダイ", "ダイ"),
        ("コーヒー", "コーヒー"),  # the long-vowel mark is sound, not notation
    ],
)
def test_ac001_14_notation_marks_are_removed_before_synthesis(raw, spoken):
    assert speakable_reading(raw) == spoken


@pytest.mark.parametrize("raw", ["", "   ", "…", "hito", "123", ".-"])
def test_ac001_14_text_with_nothing_japanese_is_rejected(raw):
    assert speakable_reading(raw) == ""

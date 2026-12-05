"""normalize_reading: STT punctuation must not fail an otherwise-correct recall answer."""
import pytest

from app.utils.japanese import normalize_reading


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("いま。", "いま"),       # STT appends a sentence mark
        ("コン、", "こん"),       # katakana → hiragana, drop comma
        ("  ひと ！", "ひと"),    # surrounding space + punctuation
        ("な に", "なに"),         # internal space
        ("コーヒー", "こーひー"),  # long-vowel mark ー is kept (meaningful)
        ("ヒト", "ひと"),          # plain katakana → hiragana
    ],
)
def test_normalize_strips_punctuation_not_long_vowel(raw, expected):
    assert normalize_reading(raw) == expected

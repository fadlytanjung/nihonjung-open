"""Kana ↔ romaji (spec 005, AC-005-15): the romaji line under review text and the kana a token's
romaji stands for. Wapuro-style Hepburn, as the exercise data writes it (benkyou, oosaka)."""
import itertools

import pytest

from app.utils.kana import kana_to_romaji, romaji_to_hiragana


@pytest.mark.parametrize(("kana", "romaji"), [
    ("かようび", "kayoubi"),
    ("ろっぴゃく", "roppyaku"),
    ("きって", "kitte"),
    ("まっちゃ", "matcha"),
    ("しんぶん", "shinbun"),
    ("きんえん", "kin'en"),
    ("こんや", "kon'ya"),
    ("ちゅうごく", "chuugoku"),
    ("じしょ", "jisho"),
    ("ふつか", "futsuka"),
    ("ぢ づ", "ji zu"),
    ("コーヒー", "koohii"),
    ("ジュース", "juusu"),
    ("パーティー", "paatii"),
    ("フォーク", "fooku"),
    ("を", "o"),
    ("あした いきます。", "ashita ikimasu."),
])
def test_ac005_15_kana_to_romaji(kana: str, romaji: str) -> None:
    assert kana_to_romaji(kana) == romaji


@pytest.mark.parametrize(("kana", "romaji"), [("は", "wa"), ("へ", "e"), ("を", "o"), ("に", "ni")])
def test_ac005_15_a_particle_on_its_own_reads_as_spoken(kana: str, romaji: str) -> None:
    assert kana_to_romaji(kana, particle=True) == romaji
    assert kana_to_romaji("はな") == "hana"  # inside a word は stays ha


def test_ac005_15_text_without_kana_passes_through() -> None:
    assert kana_to_romaji("3") == "3"
    assert kana_to_romaji("") == ""


@pytest.mark.parametrize(("romaji", "kana"), [
    ("gakusei", "がくせい"),
    ("san-jikan", "さんじかん"),
    ("oosaka-made", "おおさかまで"),
    ("shigoto-o-shimashita", "しごとおしました"),
    ("otoko no hito ga", "おとこのひとが"),
    ("konnichiwa", "こんにちわ"),
    ("kin'en", "きんえん"),
    ("kitte", "きって"),
    ("matcha", "まっちゃ"),
    ("nichiyoubi", "にちようび"),
    ("Tōkyō", "とうきょう"),
    ("roppyaku", "ろっぴゃく"),
    ("ichinichi", "いちにち"),
    ("fut", "ふっ"),  # a token that ends in a small っ (降っ|て) — how the exercise data splits it
    ("tot", "とっ"),
])
def test_ac005_15_romaji_to_hiragana(romaji: str, kana: str) -> None:
    assert romaji_to_hiragana(romaji) == kana


@pytest.mark.parametrize("romaji", ["xq", "kz", "hello!", ""])
def test_ac005_15_romaji_that_is_not_japanese_gives_none(romaji: str) -> None:
    assert romaji_to_hiragana(romaji) is None


# Every hiragana syllable except the ones Hepburn writes like another (ぢ=じ, づ=ず, を=お).
_SYLLABLES = [
    *"あいうえおかきくけこさしすせそたちつてとなにぬねのはひふへほまみむめもやゆよらりるれろわん",
    *"がぎぐげござじずぜぞだでどばびぶべぼぱぴぷぺぽ",
    "きゃ", "しゅ", "ちょ", "にゃ", "ひゅ", "みょ", "りゃ", "ぎゅ", "じょ", "びゃ", "ぴゅ",
    "っか", "っさ", "った", "っぱ", "っち", "っしゃ",
]


def test_ac005_15_round_trip_over_every_pair_of_syllables() -> None:
    for a, b in itertools.product(_SYLLABLES, repeat=2):
        kana = a + b
        if kana.endswith("っ") or kana.startswith("ん"):
            continue
        assert romaji_to_hiragana(kana_to_romaji(kana)) == kana, kana

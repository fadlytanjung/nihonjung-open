"""Code-generated distractors — spec 005, AC-005-4. A derived item is shown only when its
distractors are real alternatives: never the answer, unique, kana-only for readings, and never
another valid spelling of the same reading."""
import re

import pytest

from app.services.exam_rules import (
    pick_distractors,
    reading_distractors,
    reading_variants,
    seeded_shuffle,
    slip_kind,
    written_variants,
)

HIRAGANA = re.compile(r"^[ぁ-ゖー]+$")

# Readings of real N5 words (synthetic list for the property check, from the prototype drill).
READINGS = [
    "かようび", "ろっぴゃく", "がいこく", "はいって", "はつか", "きたぐち", "がっこう", "とうきょう",
    "しんぶん", "ぎゅうにゅう", "ともだち", "でんしゃ", "せんせい", "ひだり", "おおきい", "ちいさい",
    "あたらしい", "やすみます", "としょかん", "きょう", "らいねん", "じかん", "ごご", "かわ", "やま",
    "いけ", "うみ", "そら", "はな",
]


@pytest.mark.parametrize(
    ("reading", "expected"),
    [
        ("かようび", "がようび"),      # dakuten added
        ("ろっぴゃく", "ろくぴゃく"),   # small っ removed
        ("がっこう", "がこう"),          # small っ removed
        ("ちかてつ", "ちかってつ"),      # small っ inserted
        ("がいこく", "がいごく"),        # dakuten added mid-word
        ("とうきょう", "ときょう"),      # long vowel shortened
        ("ごご", "こご"),                # dakuten removed
        ("じかん", "じいかん"),          # long vowel added
        ("きょう", "きよう"),            # small ょ → big よ
    ],
)
def test_ac005_4_reading_variants_follow_the_kana_rules(reading, expected):
    assert expected in reading_variants(reading)


@pytest.mark.parametrize("reading", READINGS)
def test_ac005_4_reading_distractors_never_equal_the_answer_and_are_unique_kana(reading):
    picked = reading_distractors(reading, pool=READINGS, exclude=set(), seed=f"v:{reading}")
    if not reading_variants(reading):
        assert picked == []          # no plausible slip → no item (random words make it too easy)
        return
    assert len(picked) == 3
    assert reading not in picked
    assert len(set(picked)) == 3
    assert all(HIRAGANA.match(p) for p in picked)


def test_ac005_4_too_few_variants_means_no_item():
    assert pick_distractors("え", ["え"], seed="x") == []        # the answer itself is not a distractor
    assert pick_distractors("て", ["で", "で"], seed="x") == []   # one unique candidate is not enough


def test_ac005_4_picking_is_deterministic_per_seed():
    vs = reading_variants("とうきょう")
    assert pick_distractors("とうきょう", vs, seed="a") == pick_distractors("とうきょう", vs, seed="a")


def test_ac005_4_written_variants_swap_look_alike_kanji():
    assert "体み" in written_variants("休み", "やすみ", {})
    assert "新間" in written_variants("新聞", "しんぶん", {})
    assert "午後" not in written_variants("午後", "ごご", {})


def test_ac005_4_written_variants_drop_other_valid_spellings_of_the_same_reading():
    # 会う and 合う are both あう: a learner who picks 合う is not wrong in the way the item claims.
    known = {"あう": {"会う", "合う"}}
    assert "合う" not in written_variants("会う", "あう", known)


def test_ac005_4_seeded_shuffle_is_a_stable_permutation():
    xs = ["a", "b", "c", "d"]
    once = seeded_shuffle(xs, "item-1")
    assert sorted(once) == xs
    assert once == seeded_shuffle(xs, "item-1")


def test_ac005_4_slips_come_first_and_other_words_only_fill_the_gap():
    # かわ has one slip (がわ); the rest come from other words of the same length.
    picked = reading_distractors("かわ", pool=["やま", "いけ", "うみ", "ともだち"], exclude=set(), seed="k")
    assert "がわ" in picked and "ともだち" not in picked and len(picked) == 3


def test_ac005_4_other_valid_readings_of_the_word_are_never_distractors():
    # 一日 is both いちにち and ついたち.
    picked = reading_distractors("ついたち", pool=["いちにち", "ようか", "ここのか", "はつか"],
                                 exclude={"いちにち"}, seed="d")
    assert "いちにち" not in picked and len(picked) == 3


def test_ac005_4_written_variants_swap_two_kanji_when_one_swap_is_not_enough():
    assert {"牛後", "午役", "牛役"} <= set(written_variants("午後", "ごご", {}))


def test_ac005_4_no_vowel_is_doubled_at_the_word_end():
    assert not any(v.endswith(("いい", "ちい")) for v in reading_variants("せんせい") + reading_variants("ともだち"))


def test_ac005_4_a_reading_without_any_slip_gives_no_item():
    assert reading_variants("やま") == []
    assert reading_distractors("やま", pool=["かわ", "いけ", "うみ", "そら"], exclude=set(), seed="y") == []


def test_ac005_4_gap_fillers_are_the_most_similar_readings():
    # ねこ has one slip (ねご); fillers should share kana with it rather than be random words.
    pool = ["ねる", "ねつ", "いぬ", "はこ", "そら", "うみ", "やま", "いけ", "あめ", "かさ", "みみ", "くち"]
    picked = reading_distractors("ねこ", pool=pool, exclude=set(), seed="n")
    assert "ねご" in picked
    assert set(picked) - {"ねご"} <= {"ねっこ", "ねる", "ねつ", "はこ"}


# ── AC-005-19: a wrong reading names its slip ────────────────────────────────────────────────
@pytest.mark.parametrize(("reading", "variant", "kind"), [
    ("がっこう", "かっこう", "voicing"),
    ("がっこう", "がこう", "small_tsu"),
    ("がっこう", "がっこ", "long_vowel"),
    ("きょう", "きよう", "small_kana"),
    ("ごご", "ごぜん", None),        # another word, not a slip
    ("ごご", "ごご", None),
])
def test_ac005_19_a_wrong_reading_names_its_slip(reading: str, variant: str, kind: str | None) -> None:
    assert slip_kind(reading, variant) == kind


@pytest.mark.parametrize("reading", ["がっこう", "きょう", "せんせい", "びょういん", "ちょっと", "かようび"])
def test_ac005_19_every_slip_variant_has_a_kind(reading: str) -> None:
    variants = reading_variants(reading)
    assert variants and all(slip_kind(reading, v) for v in variants)

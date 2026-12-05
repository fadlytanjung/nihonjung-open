"""Pure rules behind kanji explain — spec 001. Readings are code, and the model's words are
checked by code before a learner sees them."""
from types import SimpleNamespace

from app.schemas.kanji import KanjiExplainDraft, SampleSentenceOut, SampleWordOut
from app.services.kanji_explain_rules import (
    check_draft,
    compounds_for_prompt,
    reading_hint,
    repair_draft,
    speak_text,
)

GUIDE_EN = (
    "This kanji is read in two ways and you will meet both early on. When it stands alone it "
    "is read with the native reading, and when it is part of a longer word it usually takes "
    "the borrowed reading. You can hear the difference in the sample words below, so listen to "
    "each one and repeat it."
)
GUIDE_ID = (
    "Kanji ini dibaca dengan dua cara dan kamu akan sering bertemu keduanya. Saat berdiri "
    "sendiri kanji ini dibaca dengan bacaan asli Jepang, dan saat menjadi bagian dari kata "
    "majemuk biasanya dipakai bacaan serapan. Dengarkan contoh kata di bawah ini dan ulangi "
    "setiap kata agar kamu ingat."
)


def _vocab(surface, reading, gloss_id=None, gloss_en=None):
    return SimpleNamespace(surface=surface, reading=reading, gloss_id=gloss_id, gloss_en=gloss_en, lesson=1)


LIB = [
    _vocab("右手", "みぎて", "Tangan kanan", "right hand"),
    _vocab("左右", "さゆう", "Kanan dan kiri", "right and left"),
    _vocab("右足", "みぎあし", "Kaki kanan", None),
]


def _draft(**kw) -> KanjiExplainDraft:
    base = dict(
        headline="👉 Right",
        meaning_summary="This kanji means the right side, the opposite of the left. 👉",
        mnemonic="Imagine a hand that is pointing to the right while you wave with the other. ✋",
        reading_guide=GUIDE_EN,
        sample_words=[SampleWordOut(surface="右手", reading="みぎて", romaji="migite", gloss="right hand")],
        sample_sentences=[
            SampleSentenceOut(ja="右を見てください。", furigana="みぎをみてください。",
                              romaji="Migi o mite kudasai", gloss="Please look to the right.")
        ],
    )
    base.update(kw)
    return KanjiExplainDraft(**base)


# ── AC-001-5 ────────────────────────────────────────────────────────────────────────────────
def test_ac001_5_reading_hint_is_built_from_the_row():
    assert reading_hint(["ジン", "ニン"], ["ひと"]) == "訓 ひと · 音 ジン, ニン"


def test_ac001_5_reading_hint_omits_an_empty_side_and_okurigana_marks():
    assert reading_hint(["フ", "ブ"], []) == "音 フ, ブ"
    assert reading_hint([], ["まる.い", "まる", "ひと-"]) == "訓 まるい, まる, ひと"
    assert reading_hint([], []) == ""


def test_ac001_5_reading_hint_drops_duplicates_after_cleaning():
    assert reading_hint([], ["まど.か", "まどか"]) == "訓 まどか"


# ── AC-001-6 ────────────────────────────────────────────────────────────────────────────────
def test_ac001_6_speak_text_is_first_kun_then_first_on_in_hiragana():
    assert speak_text(["エン"], ["まる.い", "まる"]) == "まるい"
    assert speak_text(["ダイ"], []) == "だい"
    assert speak_text([], []) == ""


# ── AC-001-4 ────────────────────────────────────────────────────────────────────────────────
def test_ac001_4_compounds_carry_one_gloss_in_ui_lang():
    en = compounds_for_prompt(LIB, "en")
    assert en[0] == {"surface": "右手", "reading": "みぎて", "gloss": "right hand"}
    idn = compounds_for_prompt(LIB, "id")
    assert idn[0]["gloss"] == "Tangan kanan"


def test_ac001_4_missing_gloss_is_marked_for_translation_not_passed_as_a_gloss():
    row = compounds_for_prompt(LIB, "en")[2]
    assert "gloss" not in row
    assert row["translate_gloss_from_id"] == "Kaki kanan"


# ── AC-001-2 ────────────────────────────────────────────────────────────────────────────────
def test_ac001_2_a_good_draft_has_no_problems():
    assert check_draft(_draft(), char="右", ui_lang="en", vocab=LIB) == []


def test_ac001_2_missing_sections_and_a_short_guide_are_reported():
    problems = check_draft(_draft(mnemonic=" ", reading_guide="Too short."), char="右", ui_lang="en", vocab=LIB)
    assert any("mnemonic" in p for p in problems)
    assert any("reading_guide" in p for p in problems)


def test_ac001_2_no_lesson_at_all_is_a_problem():
    assert check_draft(None, char="右", ui_lang="en", vocab=LIB)


def test_ac001_2_repair_drops_words_and_sentences_without_the_kanji():
    d = _draft(
        sample_words=[
            SampleWordOut(surface="左手", reading="ひだりて", romaji="hidarite", gloss="left hand"),
            SampleWordOut(surface="右手", reading="みぎて", romaji="migite", gloss="right hand"),
        ],
        sample_sentences=[
            SampleSentenceOut(ja="左を見てください。", furigana="ひだりをみてください。", romaji="Hidari o mite kudasai", gloss="Look left."),
        ],
    )
    fixed = repair_draft(d, char="右", ui_lang="en", vocab=LIB)
    assert [w.surface for w in fixed.sample_words] == ["右手"]
    assert fixed.sample_sentences == []
    assert any("sample sentence" in p for p in check_draft(fixed, char="右", ui_lang="en", vocab=LIB))


# ── AC-001-3 ────────────────────────────────────────────────────────────────────────────────
def test_ac001_3_indonesian_prose_in_an_english_lesson_is_reported():
    d = _draft(mnemonic="Gambar tangan yang menunjuk ke arah kanan dan tidak ke kiri.")
    assert any("mnemonic" in p for p in check_draft(d, char="右", ui_lang="en", vocab=LIB))


def test_ac001_3_a_mixed_language_field_is_reported():
    d = _draft(mnemonic="Gambar tangan yang menunjuk ke arah kanan. This kanji is the hand that points to the right.")
    assert any("mnemonic" in p for p in check_draft(d, char="右", ui_lang="en", vocab=LIB))


def test_ac001_3_english_prose_in_an_indonesian_lesson_is_reported():
    d = _draft(reading_guide=GUIDE_EN)
    assert any("reading_guide" in p for p in check_draft(d, char="右", ui_lang="id", vocab=LIB))
    ok = _draft(
        headline="👉 Kanan",
        meaning_summary="Kanji ini berarti sisi kanan, lawan dari kiri. 👉",
        mnemonic="Bayangkan sebuah tangan yang menunjuk ke kanan saat kamu melambai. ✋",
        reading_guide=GUIDE_ID,
        sample_words=[SampleWordOut(surface="右手", reading="みぎて", romaji="migite", gloss="Tangan kanan")],
        sample_sentences=[SampleSentenceOut(ja="右を見てください。", furigana="みぎをみてください。", romaji="Migi o mite kudasai", gloss="Tolong lihat ke kanan.")],
    )
    assert check_draft(ok, char="右", ui_lang="id", vocab=LIB) == []


def test_ac001_3_a_sentence_gloss_in_the_other_language_is_reported():
    d = _draft(sample_sentences=[SampleSentenceOut(ja="右を見てください。", furigana="みぎをみてください。", romaji="Migi o mite kudasai", gloss="Tolong lihat ke arah kanan.")])
    assert any("gloss" in p for p in check_draft(d, char="右", ui_lang="en", vocab=LIB))


# ── AC-001-4 / AC-001-7 ─────────────────────────────────────────────────────────────────────
def test_ac001_4_repair_replaces_a_leaked_gloss_with_the_library_gloss():
    d = _draft(sample_words=[SampleWordOut(surface="右手", reading="みぎて", romaji="migite", gloss="Tangan kanan")])
    fixed = repair_draft(d, char="右", ui_lang="en", vocab=LIB)
    assert fixed.sample_words[0].gloss == "right hand"


def test_ac001_4_a_leaked_gloss_with_no_library_translation_is_reported():
    d = _draft(sample_words=[SampleWordOut(surface="右足", reading="みぎあし", romaji="migiashi", gloss="Kaki kanan")])
    fixed = repair_draft(d, char="右", ui_lang="en", vocab=LIB)
    assert any("右足" in p for p in check_draft(fixed, char="右", ui_lang="en", vocab=LIB))


def test_ac001_7_repair_restores_the_library_reading():
    d = _draft(sample_words=[SampleWordOut(surface="左右", reading="ひだりみぎ", romaji="hidari migi", gloss="right and left")])
    fixed = repair_draft(d, char="右", ui_lang="en", vocab=LIB)
    assert fixed.sample_words[0].reading == "さゆう"
    assert fixed.sample_words[0].romaji == ""  # the model's romaji described the wrong reading


def test_ac001_2_a_non_kana_reading_is_dropped():
    d = _draft(sample_words=[SampleWordOut(surface="右折", reading="usetsu", romaji="usetsu", gloss="right turn")])
    assert repair_draft(d, char="右", ui_lang="en", vocab=LIB).sample_words == []


def test_product_rule_a_jlpt_level_is_reported():
    d = _draft(meaning_summary="This N5 kanji means the right side of something you see. 👉")
    assert any("JLPT" in p for p in check_draft(d, char="右", ui_lang="en", vocab=LIB))

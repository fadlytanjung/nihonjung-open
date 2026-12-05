"""Readings for review (spec 005, AC-005-14/15): furigana markup over every kanji, a romaji line,
explanations in both app languages — built by code for vocab and exercise items."""
import uuid

import pytest

from pydantic import ValidationError

from app.schemas.exam import CuratedSet, ExerciseRow, JaText, VocabRow
from app.services.exam_bank import build_bank, complete_from_bank, derive_vocab_items, map_exercise_items
from app.services.exam_reading import align, bare_kanji, plain
from app.utils.kana import kana_to_romaji


@pytest.mark.parametrize(("surface", "reading", "markup"), [
    ("火曜日", "かようび", "{火曜日|かようび}"),
    ("食べます", "たべます", "{食|た}べます"),
    ("男の人が", "おとこのひとが", "{男|おとこ}の{人|ひと}が"),
    ("お金", "おかね", "お{金|かね}"),
    ("食べ物", "たべもの", "{食|た}べ{物|もの}"),
    ("仕事をしました", "しごとおしました", "{仕事|しごと}をしました"),  # を read as お
    ("日本は", "にほんわ", "{日本|にほん}は"),  # は read as わ
    ("3時間", "さんじかん", "{3時間|さんじかん}"),
    ("3つ", "みっつ", "3つ"),  # a digit alone takes no ruby
    ("わたし", "わたし", "わたし"),
])
def test_ac005_15_align_puts_each_reading_over_its_kanji_run(surface: str, reading: str, markup: str) -> None:
    assert align(surface, reading) == markup
    assert plain(markup) == surface


def test_ac005_15_align_falls_back_to_the_whole_word_when_kana_disagree() -> None:
    assert align("休み", "やすむ") == "{休み|やすむ}"


def test_ac005_15_plain_and_bare_kanji() -> None:
    markup = "あしたは [[{火曜日|かようび}]]です。{学校|がっこう}へ 行きます"
    assert plain(markup) == "あしたは [[火曜日]]です。学校へ 行きます"
    assert bare_kanji(markup) == {"行"}


def _v(surface: str, reading: str, gloss_id: str, gloss_en: str) -> VocabRow:
    return VocabRow(id=uuid.uuid4(), surface=surface, reading=reading, gloss_id=gloss_id, gloss_en=gloss_en)


VOCAB = [
    _v("火曜日", "かようび", "Selasa", "Tuesday"), _v("休み", "やすみ", "libur", "rest"),
    _v("新聞", "しんぶん", "koran", "newspaper"), _v("学校", "がっこう", "sekolah", "school"),
    _v("先生", "せんせい", "guru", "teacher"), _v("電車", "でんしゃ", "kereta", "train"),
    _v("川", "かわ", "sungai", "river"), _v("山", "やま", "gunung", "mountain"),
]


def test_ac005_15_vocab_reading_item_reads_its_target_with_the_key() -> None:
    item = next(i for i in derive_vocab_items(VOCAB) if i.id.endswith(":yomi") and i.prompt == "[[火曜日]]")
    assert item.reading is not None and item.reading.prompt is not None
    assert item.reading.prompt.ruby == "[[{火曜日|かようび}]]"
    assert item.reading.prompt.ruby.count("|" + item.options[item.answer] + "}") == 1
    assert item.reading.prompt.romaji == "kayoubi"
    assert item.reading.options is not None
    for opt, r in zip(item.options, item.reading.options, strict=True):
        assert r is not None and r.ruby == opt and r.romaji == kana_to_romaji(opt)


def test_ac005_14_vocab_items_explain_in_both_languages_with_the_reading() -> None:
    item = next(i for i in derive_vocab_items(VOCAB) if i.prompt == "[[火曜日]]")
    assert "{火曜日|かようび}" in item.explanation and "kayoubi" in item.explanation and "Selasa" in item.explanation
    assert item.explanation_en is not None
    assert "{火曜日|かようび}" in item.explanation_en and "Tuesday" in item.explanation_en


def test_ac005_15_written_form_item_gives_a_reading_only_to_the_real_word() -> None:
    item = next(i for i in derive_vocab_items(VOCAB) if i.id.endswith(":hyouki") and i.prompt == "[[かようび]]")
    assert item.reading is not None and item.reading.prompt is not None and item.reading.options is not None
    assert item.reading.prompt.ruby == "[[かようび]]" and item.reading.prompt.romaji == "kayoubi"
    key = item.reading.options[item.answer]
    assert key is not None and key.ruby == "{火曜日|かようび}"
    assert all(r is None for k, r in enumerate(item.reading.options) if k != item.answer)  # look-alikes are not words


MCQ = ExerciseRow(
    id=uuid.uuid4(), type="mcq", skill="grammar",
    content={"ja": "わたしは 毎日 7時に 起きます。", "tokens": ["わたし", "は", "毎日", "7時", "に", "起きます"],
             "token_romaji": ["watashi", "wa", "mainichi", "shichi-ji", "ni", "okimasu"], "blank_index": 4,
             "options": [{"id": "に"}, {"id": "で"}, {"id": "を"}],
             "romaji": "watashi wa mainichi shichiji ni okimasu",
             "meaning_id": "Saya bangun jam 7 setiap hari.", "meaning_en": "I get up at 7 every day."},
    grading={"answer": 0}, explanation_en="「に」 marks a point in time.",
)
BUILD = ExerciseRow(
    id=uuid.uuid4(), type="build_sentence", skill="grammar",
    content={"tokens": ["四つ", "買いました", "みかん", "を"], "token_romaji": ["yottsu", "kaimashita", "mikan", "o"],
             "meaning_id": "Saya membeli 4 buah jeruk.", "meaning_en": "I bought four oranges.",
             "translation_id": "みかんを 四つ 買いました。"},
    grading={"order": [2, 3, 0, 1]}, explanation_en="The object comes before the counter.",
)


def test_ac005_15_grammar_item_reads_the_question_and_the_complete_sentence() -> None:
    (item,) = map_exercise_items([MCQ])
    r = item.reading
    assert r is not None and r.prompt is not None and r.sentence is not None and r.options is not None
    assert r.prompt.ruby == "わたしは {毎日|まいにち} {7時|しちじ}（　　） {起|お}きます。"
    assert plain(r.prompt.ruby) == item.prompt
    assert r.sentence.ruby == "わたしは {毎日|まいにち} {7時|しちじ}に {起|お}きます。"
    assert r.sentence.romaji == "watashi wa mainichi shichiji ni okimasu"
    assert [(o.ruby, o.romaji) for o in r.options if o] == [("に", "ni"), ("で", "de"), ("を", "o")]


def test_ac005_14_grammar_item_explains_in_both_languages() -> None:
    (item,) = map_exercise_items([MCQ])
    assert item.explanation and item.explanation_en and item.explanation != item.explanation_en
    assert "「に」 marks a point in time." in item.explanation_en


def test_ac005_15_build_item_reads_each_piece_and_the_sentence() -> None:
    (item,) = map_exercise_items([BUILD])
    r = item.reading
    assert r is not None and r.sentence is not None and r.options is not None
    assert r.sentence.ruby == "みかんを {四|よっ}つ {買|か}いました。"
    assert r.sentence.romaji == "mikan o yottsu kaimashita"
    pieces = {o.ruby: o.romaji for o in r.options if o}
    assert pieces["{四|よっ}つ"] == "yottsu" and pieces["{買|か}いました"] == "kaimashita"


def test_ac005_15_option_readings_follow_the_shuffle_and_cover_every_kanji() -> None:
    bank = build_bank(CuratedSet(set_version="t", origin="test", items=[]), derive_vocab_items(VOCAB), map_exercise_items([MCQ, BUILD]))
    assert bank.by_id
    for item in bank.by_id.values():
        r = item.reading
        assert r is not None and r.options is not None and len(r.options) == len(item.options)
        for opt, o in zip(item.options, r.options, strict=True):
            if o is not None:
                assert plain(o.ruby) == opt
                assert not bare_kanji(o.ruby)
        for text in (r.prompt, r.sentence):
            if text is not None:
                assert not bare_kanji(text.ruby), text.ruby


# ── AC-005-17/18: translations ───────────────────────────────────────────────────────────────
def test_ac005_17_a_translation_has_one_line_per_japanese_line() -> None:
    assert JaText(ruby="A「はい。」\nB「いいえ。」", meaning_id="A: Ya.\nB: Tidak.").meaning_id
    assert JaText(ruby="やまださんへ\n\nたなか", meaning_en="To Yamada-san\n\nTanaka").meaning_en
    with pytest.raises(ValidationError):
        JaText(ruby="A「はい。」\nB「いいえ。」", meaning_en="A: Yes. B: No.")


def test_ac005_17_vocab_items_translate_the_target_and_the_key_only() -> None:
    items = derive_vocab_items(VOCAB)
    for kind in ("yomi", "hyouki"):
        item = next(i for i in items if i.id.endswith(f":{kind}") and "かようび" in (i.prompt or "") + "".join(i.options))
        r = item.reading
        assert r is not None and r.prompt is not None and r.options is not None
        assert (r.prompt.meaning_id, r.prompt.meaning_en) == ("Selasa", "Tuesday"), kind
        key = r.options[item.answer]
        assert key is not None and (key.meaning_id, key.meaning_en) == ("Selasa", "Tuesday"), kind
        others = [o for k, o in enumerate(r.options) if k != item.answer and o is not None]
        assert all(o.meaning_id is None and o.meaning_en is None for o in others), kind  # misreadings


def test_ac005_17_a_grammar_sentence_carries_the_exercise_meaning_once() -> None:
    (item,) = map_exercise_items([MCQ])
    r = item.reading
    assert r is not None and r.sentence is not None and r.prompt is not None and r.options is not None
    assert (r.sentence.meaning_id, r.sentence.meaning_en) == ("Saya bangun jam 7 setiap hari.", "I get up at 7 every day.")
    assert r.prompt.meaning_id is None and r.prompt.meaning_en is None  # the blank question: the sentence carries it
    assert all(o is None or (o.meaning_id is None and o.meaning_en is None) for o in r.options)  # particles
    assert "Saya bangun" not in item.explanation and "I get up" not in (item.explanation_en or "")
    (build,) = map_exercise_items([BUILD])
    b = build.reading
    assert b is not None and b.sentence is not None and b.options is not None
    assert (b.sentence.meaning_id, b.sentence.meaning_en) == ("Saya membeli 4 buah jeruk.", "I bought four oranges.")
    assert all(o is None or (o.meaning_id is None and o.meaning_en is None) for o in b.options)  # fragments
    assert "four oranges" not in (build.explanation_en or "") and "jeruk" not in build.explanation


def test_ac005_18_a_stored_copy_follows_the_banks_current_reading() -> None:
    current = next(i for i in derive_vocab_items(VOCAB) if i.id.endswith(":yomi"))
    assert current.reading is not None and current.reading.prompt is not None
    older = current.reading.model_copy(update={"prompt": current.reading.prompt.model_copy(
        update={"romaji": "old", "meaning_id": None, "meaning_en": None})})
    stored = current.model_copy(update={"reading": older, "explanation": "lama", "explanation_en": "old"})
    done = complete_from_bank(stored, current)
    assert done.reading == current.reading
    assert (done.explanation, done.explanation_en) == (current.explanation, current.explanation_en)
    changed = stored.model_copy(update={"prompt": (stored.prompt or "") + " "})
    assert complete_from_bank(changed, current) == changed  # another text: left as stored

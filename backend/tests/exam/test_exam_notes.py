"""Notes on the choices of kanji and particle questions — spec 005, AC-005-19. Pure, no I/O."""
import uuid

import pytest

from app.schemas.exam import CuratedSet, ExamItem, GlossEntry, ItemReading, JaText, KanjiRow, VocabRow
from app.services.exam_bank import build_bank, derive_vocab_items
from app.services.exam_notes import annotate, look_alike_note, notes_context, reading_note
from app.services.exam_reading import kana_only, plain, word


def _v(surface: str, reading: str, gloss_id: str, gloss_en: str) -> VocabRow:
    return VocabRow(id=uuid.uuid4(), surface=surface, reading=reading, gloss_id=gloss_id, gloss_en=gloss_en)


VOCAB = [
    _v("午後", "ごご", "siang/sore", "P.M."), _v("午前", "ごぜん", "pagi", "A.M."),
    _v("休み", "やすみ", "libur", "rest"), _v("本", "ほん", "buku", "book"), _v("木", "き", "pohon", "tree"),
    _v("火曜日", "かようび", "Selasa", "Tuesday"), _v("学校", "がっこう", "sekolah", "school"),
    _v("先生", "せんせい", "guru", "teacher"), _v("電車", "でんしゃ", "kereta", "train"),
]
KANJI = [
    KanjiRow(char="休", on_yomi=("キュウ",), kun_yomi=("やす.む",), meaning_id="istirahat", meaning_en="rest"),
    KanjiRow(char="体", on_yomi=("タイ",), kun_yomi=("からだ",), meaning_id="badan", meaning_en="body"),
]
GLOSSARY = {"に": GlossEntry(id="penanda waktu, tujuan", en="time, destination")}
CTX = notes_context(VOCAB, KANJI, GLOSSARY)


def _item(mondai: str, prompt: str, options: list[str], reading: list[JaText | None]) -> ExamItem:
    return ExamItem(id=f"t-{mondai}", mondai=mondai, prompt=prompt, options=options, answer=0, explanation="x",
                    explanation_en="x", reading=ItemReading(options=reading))


def _notes(item: ExamItem, lang: str = "id") -> list[str | None]:
    assert item.reading is not None and item.reading.options is not None
    return [None if o is None else (o.meaning_id if lang == "id" else o.meaning_en) for o in item.reading.options]


def test_ac005_19_a_wrong_reading_says_which_slip_or_which_word_it_is() -> None:
    opts = ["ごご", "こご", "ごぜん", "ここ"]
    out = annotate(_item("moji_1", "[[午後]]", opts, [kana_only(o) for o in opts]), CTX)
    ids, ens = _notes(out), _notes(out, "en")
    assert ids[0] is None                                       # the key keeps its own meaning
    assert ids[1] is not None and "tenten" in ids[1] and ens[1] is not None and "voicing" in ens[1]
    assert ids[2] == "Bacaan kata lain: {午前|ごぜん} = pagi" and ens[2] == "Another word's reading: {午前|ごぜん} = A.M."
    assert ids[3] == "Bukan bacaan kata ini." and ens[3] == "Not this word's reading."


@pytest.mark.parametrize(("key", "option", "note_id", "note_en"), [
    ("ごご", "こご", "Salah baca: こ seharusnya ご (tenten/maru).", "Misreading: こ should be ご (voicing mark)."),
    ("がっこう", "がこう", "Salah baca: っ kecil (bunyi ganda) hilang.", "Misreading: the small っ (double consonant) is missing."),
    ("がっこう", "がくこう", "Salah baca: く seharusnya っ kecil (bunyi ganda).", "Misreading: く should be a small っ (double consonant)."),
    ("がこう", "がっこう", "Salah baca: kata ini tanpa っ kecil.", "Misreading: this word has no small っ."),
    ("がっこう", "がっこ", "Salah baca: bunyi panjang う hilang.", "Misreading: the long vowel う is missing."),
    ("ここ", "こうこ", "Salah baca: kata ini tanpa bunyi panjang う.", "Misreading: this word has no long vowel う."),
    ("きょう", "きよう", "Salah baca: よ seharusnya ょ kecil.", "Misreading: よ should be a small ょ."),
])
def test_ac005_19_a_slip_note_names_the_kana_that_slipped(key: str, option: str, note_id: str, note_en: str) -> None:
    assert reading_note(key, option, notes_context([], [], {})) == (note_id, note_en)


def test_ac005_19_two_swapped_kanji_read_as_two_sentences() -> None:
    kanji = [KanjiRow(char="回", on_yomi=("カイ",), kun_yomi=("まわる",), meaning_id="kali; berputar", meaning_en="times; turn"),
             KanjiRow(char="口", on_yomi=("コウ",), kun_yomi=("くち",), meaning_id="mulut", meaning_en="mouth")]
    note = look_alike_note("四回", "回口", notes_context([], kanji, {}))
    assert note == ("Bukan kata. 回 (カイ・まわる) = kali; berputar, mirip 四. 口 (コウ・くち) = mulut, mirip 回.",
                    "Not a word. 回 (カイ・まわる) = times; turn, looks like 四. 口 (コウ・くち) = mouth, looks like 回.")


def test_ac005_19_a_look_alike_names_its_kanji_without_reading_the_non_word() -> None:
    opts = ["休み", "体み", "末み"]
    out = annotate(_item("moji_2", "[[やすみ]]", opts, [word("休み", "やすみ"), None, None]), CTX)
    r = out.reading
    assert r is not None and r.options is not None
    look = r.options[1]
    assert look is not None and look.ruby == "体み" and look.romaji is None   # not a word: no furigana, no romaji
    assert look.meaning_id == "Bukan kata: 体 (タイ・からだ) = badan, mirip 休."
    assert look.meaning_en == "Not a word: 体 (タイ・からだ) = body, looks like 休."
    unknown = r.options[2]
    assert unknown is not None and unknown.meaning_id == "Bukan kata: 末 mirip 休." and unknown.meaning_en == "Not a word: 末 looks like 休."


def test_ac005_19_a_look_alike_that_is_a_word_reads_as_that_word() -> None:
    opts = ["木", "本", "休"]
    out = annotate(_item("moji_2", "[[き]]", opts, [word("木", "き"), None, None]), CTX)
    other = out.reading.options[1] if out.reading and out.reading.options else None
    assert other is not None and other.ruby == "{本|ほん}" and other.romaji == "hon"
    assert other.meaning_id == "Kata lain: {本|ほん} = buku" and other.meaning_en == "Another word: {本|ほん} = book"


def test_ac005_19_a_grammar_choice_takes_its_glossary_note_and_a_seed_note_wins() -> None:
    opts = ["に", "で", "を"]
    seeded = JaText(ruby="で", romaji="de", meaning_id="tempat kegiatan", meaning_en="place of an action")
    readings = [kana_only("に", particle=True), seeded, kana_only("を", particle=True)]
    out = annotate(_item("bunpou_1", "（　　）", opts, readings), CTX)
    assert _notes(out) == ["penanda waktu, tujuan", "tempat kegiatan", None]     # を: not in this glossary
    assert _notes(out, "en") == ["time, destination", "place of an action", None]


def test_ac005_19_the_bank_notes_every_choice_of_its_kanji_items() -> None:
    bank = build_bank(CuratedSet(set_version="t", origin="test", items=[]), derive_vocab_items(VOCAB), [], notes=CTX)
    kanji_items = [i for i in bank.by_id.values() if i.mondai in ("moji_1", "moji_2")]
    assert kanji_items
    for item in kanji_items:
        r = item.reading
        assert r is not None and r.options is not None
        for k, (opt, o) in enumerate(zip(item.options, r.options, strict=True)):
            assert o is not None and o.meaning_id and o.meaning_en, (item.id, k)
            assert plain(o.ruby) == opt, (item.id, k)            # notes follow the shuffle

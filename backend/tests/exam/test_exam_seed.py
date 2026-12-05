"""Curated set A is valid and can fill a full simulation on its own — spec 005, AC-005-4."""
import json
import re
from collections import Counter
from pathlib import Path

import pytest
from pydantic import ValidationError

import app
from app.schemas.exam import CuratedSet, ExamItem
from app.services.exam_layout import MONDAI
from app.services.exam_bank import build_bank
from app.services.exam_bank_service import load_glossary, load_look_alike_kanji
from app.services.exam_rules import LOOK_ALIKE_CHARS
from app.services.exam_notes import notes_context
from app.services.exam_reading import align, bare_kanji, has_kanji, plain

RUBY_READING = re.compile(r"\{[^{}|]+\|([^{}|]+)\}")

SEED = Path(app.__file__).parent / "data" / "exam" / "n5_set_a.json"


@pytest.fixture(scope="module")
def curated() -> CuratedSet:
    return CuratedSet.model_validate(json.loads(SEED.read_text(encoding="utf-8")))


def test_ac005_4_every_curated_item_validates(curated):
    assert len(curated.items) == 67
    for it in curated.items:
        assert it.options[it.answer]            # the key names a real option
        assert it.explanation.strip()


def test_ac005_4_curated_set_covers_every_mondai_at_its_official_count(curated):
    have = Counter(i.mondai for i in curated.items)
    for m in MONDAI:
        assert have[m.id] >= m.count, m.id


def test_ac005_4_no_curated_text_carries_html(curated):
    for it in curated.items:
        for text in (it.prompt, it.passage, it.explanation, *it.options):
            assert text is None or "<" not in text, it.id


@pytest.mark.parametrize(
    "bad",
    [
        {"options": ["a", "a", "b"]},                 # duplicate option
        {"options": ["a", "b"]},                      # too few
        {"answer": 3},                                # key outside the options
        {"explanation": ""},                          # no explanation
        {"mondai": "moji_9"},                         # unknown mondai
    ],
)
def test_ac005_4_invalid_items_are_rejected(bad):
    base = {"id": "x", "mondai": "moji_1", "prompt": "[[川]]", "options": ["かわ", "やま", "いけ"],
            "answer": 0, "explanation": "川 = かわ"}
    with pytest.raises(ValidationError):
        ExamItem.model_validate({**base, **bad})


# ── readable review (AC-005-14/15) ───────────────────────────────────────────────────────────
def _texts(it: ExamItem):
    """(name, shown text, reading) for every Japanese text of an item that has a reading."""
    r = it.reading
    assert r is not None, it.id
    pairs = [("prompt", it.prompt, r.prompt), ("passage", it.passage, r.passage), ("ask", it.ask, r.ask)]
    assert r.options is not None, it.id
    pairs += [(f"option {k}", o, ro) for k, (o, ro) in enumerate(zip(it.options, r.options, strict=True))]
    if it.script is not None:
        assert r.script is not None, it.id
        pairs += [(f"line {k}", s.text, rs) for k, (s, rs) in enumerate(zip(it.script, r.script, strict=True))]
    return pairs


def test_ac005_14_every_curated_item_explains_in_both_languages(curated):
    for it in curated.items:
        assert it.explanation_en and it.explanation_en.strip(), it.id
        assert it.explanation_en != it.explanation, it.id


def test_ac005_15_every_curated_reading_spells_the_text_shown(curated):
    for it in curated.items:
        for name, shown, reading in _texts(it):
            if shown is None or reading is None:
                continue
            assert plain(reading.ruby) == shown, (it.id, name)


def test_ac005_15_every_kanji_in_a_curated_item_has_a_reading(curated):
    for it in curated.items:
        for name, shown, reading in _texts(it):
            if shown is None:
                continue
            if it.mondai == "moji_2" and name.startswith("option") and name != f"option {it.answer}":
                assert reading is None, (it.id, name)  # a look-alike is not a word: no reading
                continue
            if bare_kanji(shown):
                assert reading is not None, (it.id, name)
            if reading is not None:
                assert not bare_kanji(reading.ruby), (it.id, name, reading.ruby)
        s = it.reading.sentence if it.reading else None
        assert s is None or not bare_kanji(s.ruby), it.id
        for text in (it.explanation, it.explanation_en or ""):
            assert not bare_kanji(text), (it.id, text)


def test_ac005_15_a_kanji_reading_item_reads_its_target_with_the_key(curated):
    for it in curated.items:
        if it.mondai != "moji_1":
            continue
        assert it.reading is not None and it.reading.prompt is not None
        target = re.search(r"\[\[(.*?)\]\]", it.reading.prompt.ruby)
        assert target is not None, it.id
        readings = "".join(RUBY_READING.findall(target.group(1)))
        kana = re.sub(r"\{[^{}|]+\|[^{}|]+\}", "", target.group(1))
        assert readings and readings in it.options[it.answer], it.id
        assert it.options[it.answer].endswith(kana) or not kana, it.id


def test_ac005_15_a_question_with_a_blank_has_its_complete_sentence(curated):
    for it in curated.items:
        has_blank = bool(it.prompt and "（　" in it.prompt) or it.build is not None or it.mondai == "bunpou_3"
        if has_blank:
            assert it.reading is not None and it.reading.sentence is not None, it.id
            assert it.reading.sentence.romaji, it.id
            assert it.options[it.answer].replace(" ", "") in plain(it.reading.sentence.ruby).replace(" ", ""), it.id


# ── translations (AC-005-17) ─────────────────────────────────────────────────────────────────
_WORD_CHOICES = ("moji_3", "moji_4", "dokkai_", "choukai_")   # choices that are words or sentences
_BLANK_MARK = re.compile(r"\[\d\]")


def _translated(it: ExamItem):
    """(name, reading) for every text of an item that must carry a translation."""
    r = it.reading
    assert r is not None, it.id
    out = [("sentence", r.sentence), ("passage", r.passage), ("ask", r.ask)]
    if r.prompt is not None and "（　" not in r.prompt.ruby and not _BLANK_MARK.fullmatch(r.prompt.ruby):
        out.append(("prompt", r.prompt))
    out += [(f"line {k}", s) for k, s in enumerate(r.script or [])]
    if it.mondai.startswith(_WORD_CHOICES):
        out += [(f"option {k}", o) for k, o in enumerate(r.options or [])]
    return [(name, t) for name, t in out if t is not None]


def test_ac005_17_every_curated_text_is_translated_line_by_line_in_both_languages(curated):
    for it in curated.items:
        for name, t in _translated(it):
            for lang, meaning in (("id", t.meaning_id), ("en", t.meaning_en)):
                assert meaning, (it.id, name, lang)
                for ja, line in zip(t.ruby.split("\n"), meaning.split("\n"), strict=True):
                    assert bool(ja.strip()) == bool(line.strip()), (it.id, name, lang, ja, line)
                    assert _BLANK_MARK.findall(ja) == _BLANK_MARK.findall(line), (it.id, name, lang, line)


def test_ac005_17_sentence_fragments_are_not_translated(curated):
    for it in curated.items:
        if it.mondai != "bunpou_2":
            continue
        r = it.reading
        assert r is not None, it.id
        for k, o in enumerate(r.options or []):
            assert o is None or (o.meaning_id is None and o.meaning_en is None), (it.id, k)


# ── choice notes (AC-005-19) ─────────────────────────────────────────────────────────────────
_NOTED = ("moji_1", "moji_2", "bunpou_1", "bunpou_3")


def test_ac005_19_the_glossary_reads_its_kanji_and_covers_every_curated_grammar_choice(curated):
    glossary = load_glossary()
    assert glossary
    for text, entry in glossary.items():
        assert entry.id.strip() and entry.en.strip(), text
        if has_kanji(text):
            assert entry.reading, text
            assert not bare_kanji(align(text, entry.reading)), text
    for it in curated.items:
        if it.mondai in ("bunpou_1", "bunpou_3"):
            assert all(o in glossary for o in it.options), (it.id, [o for o in it.options if o not in glossary])


def test_ac005_19_every_curated_kanji_key_carries_its_meaning(curated):
    for it in curated.items:
        if it.mondai in ("moji_1", "moji_2"):
            key = it.reading.options[it.answer] if it.reading and it.reading.options else None
            assert key is not None and key.meaning_id and key.meaning_en, it.id


def test_ac005_19_every_choice_of_a_curated_kanji_or_grammar_item_has_a_note(curated):
    bank = build_bank(curated, [], [], notes=notes_context([], [], load_glossary()))
    for it in bank.by_id.values():
        if it.mondai not in _NOTED:
            continue
        assert it.reading is not None and it.reading.options is not None, it.id
        for k, o in enumerate(it.reading.options):
            assert o is not None and o.meaning_id and o.meaning_en, (it.id, k, it.options[k])
            assert plain(o.ruby) == it.options[k], (it.id, k)


def test_ac005_19_the_look_alike_list_reads_every_kanji_a_spelling_choice_can_swap_in(curated):
    rows = {k.char: k for k in load_look_alike_kanji()}
    curated_swaps = {c for it in curated.items if it.mondai == "moji_2"
                     for k, o in enumerate(it.options) if k != it.answer for c in o if has_kanji(c)}
    assert set(LOOK_ALIKE_CHARS) | curated_swaps <= set(rows), sorted((set(LOOK_ALIKE_CHARS) | curated_swaps) - set(rows))
    for c, k in rows.items():
        assert k.meaning_id and k.meaning_en, c
        assert k.on_yomi or k.kun_yomi, c
        assert all(r and all("ァ" <= ch <= "ヶ" or ch == "ー" for ch in r) for r in k.on_yomi), c   # on: katakana
        assert all(r and all("ぁ" <= ch <= "ゖ" for ch in r) for r in k.kun_yomi), c              # kun: hiragana
    assert rows["牛"].meaning_id == "sapi"            # the kanji table glosses it from a compound (susu)

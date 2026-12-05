"""The exam bank — spec 005, AC-005-4. Curated + derived from vocab + mapped exercises; draws in
the N5 layout; the client payload never carries a key. Synthetic fixtures, no database."""
import json
import uuid
from collections import Counter
from pathlib import Path

import pytest

import app
from app.schemas.exam import CuratedSet
from app.services.exam_bank import (
    ExerciseRow,
    VocabRow,
    audio_lines,
    build_bank,
    derive_vocab_items,
    draw,
    map_exercise_items,
    to_item_out,
)
from app.services.exam_layout import MONDAI, MONDAI_BY_ID

SEED = Path(app.__file__).parent / "data" / "exam" / "n5_set_a.json"


def _v(surface, reading, gloss="arti"):
    return VocabRow(id=uuid.uuid4(), surface=surface, reading=reading, gloss_id=gloss)


VOCAB = [
    _v("火曜日", "かようび", "Selasa"), _v("休み", "やすみ", "libur"), _v("新聞", "しんぶん", "koran"),
    _v("一日", "ついたち", "tanggal 1"), _v("一日", "いちにち", "satu hari"), _v("テレビ", "てれび", "TV"),
    _v("学校", "がっこう", "sekolah"), _v("先生", "せんせい", "guru"), _v("電車", "でんしゃ", "kereta"),
    _v("川", "かわ", "sungai"), _v("山", "やま", "gunung"), _v("海", "うみ", "laut"), _v("池", "いけ", "kolam"),
    _v("Tokyo駅", "とうきょうえき", "x"),     # latin in the surface → skipped
    _v("食べます", "taberu", "makan"),         # romaji reading → skipped
]

MCQ = ExerciseRow(
    id=uuid.uuid4(), type="mcq", skill="grammar",
    content={"ja": "わたしは りょうりが すきです。", "tokens": ["わたし", "は", "りょうり", "が", "すき", "です"],
             "blank_index": 3, "options": [{"id": "が"}, {"id": "は"}, {"id": "を"}],
             "meaning_id": "Saya suka memasak."},
    grading={"answer": 0},
)
FILL = ExerciseRow(
    id=uuid.uuid4(), type="fill_blank", skill="grammar",
    content={"ja": "このへやは とても ひろい です。", "tokens": ["この", "へや", "は", "とても", "ひろい", "です"],
             "blank_index": 2, "options": [{"id": "を"}, {"id": "は"}, {"id": "が"}],
             "meaning_id": "Ruangan ini sangat luas."},
    grading={"answer": 1},
)
BUILD = ExerciseRow(
    id=uuid.uuid4(), type="build_sentence", skill="grammar",
    content={"tokens": ["四つ", "買いました", "みかん", "を"], "meaning_id": "Saya membeli 4 buah jeruk.",
             "translation_id": "みかんを 四つ 買いました。"},
    grading={"order": [2, 3, 0, 1]},
)
BUILD_LONG = ExerciseRow(
    id=uuid.uuid4(), type="build_sentence", skill="grammar",
    content={"tokens": ["行きます", "で", "学校", "バス", "へ", "わたしは"], "meaning_id": "Saya ke sekolah naik bus."},
    grading={"order": [5, 3, 1, 2, 4, 0]},
)
LISTEN = ExerciseRow(id=uuid.uuid4(), type="listen_choose", skill="listening",
                     content={"tokens": ["です", "か"], "audio_asset_id": "audio_x"}, grading={"order": [0, 1]})
TWO_OPTIONS = ExerciseRow(
    id=uuid.uuid4(), type="mcq", skill="grammar",
    content={"ja": "あれは ペンです。", "tokens": ["あれ", "は", "ペン", "です"], "blank_index": 1,
             "options": [{"id": "は"}, {"id": "が"}], "meaning_id": "Itu pena."},
    grading={"answer": 0},
)


@pytest.fixture(scope="module")
def curated() -> CuratedSet:
    return CuratedSet.model_validate(json.loads(SEED.read_text(encoding="utf-8")))


def test_ac005_4_vocab_gives_reading_items_whose_distractors_exclude_other_valid_readings():
    items = {i.id: i for i in derive_vocab_items(VOCAB)}
    tsuitachi = next(i for i in items.values() if i.mondai == "moji_1" and i.options[i.answer] == "ついたち")
    assert "いちにち" not in tsuitachi.options
    assert len(tsuitachi.options) == 4 and len(set(tsuitachi.options)) == 4
    assert tsuitachi.prompt == "[[一日]]"
    assert not any("Tokyo" in (i.prompt or "") for i in items.values())
    assert not any("taberu" in i.options for i in items.values())
    assert not any(i.options[i.answer] == "てれび" for i in items.values())  # no kanji → no 漢字読み item


def test_ac005_4_vocab_gives_writing_items_only_when_look_alikes_exist():
    writing = [i for i in derive_vocab_items(VOCAB) if i.mondai == "moji_2"]
    keys = {i.options[i.answer] for i in writing}
    assert {"休み", "新聞", "学校", "先生", "電車"} <= keys
    assert "火曜日" in keys          # 日 has look-alikes (目, 白…)
    for i in writing:
        readings = {v.reading for v in VOCAB if v.surface == i.options[i.answer]}
        assert i.prompt is not None and i.prompt.strip("[]") in readings


def test_ac005_4_grammar_exercises_become_bunpou_1_with_the_blank_in_place():
    items = map_exercise_items([MCQ, FILL])
    mcq = next(i for i in items if i.id == f"x:{MCQ.id}")
    assert mcq.mondai == "bunpou_1"
    assert mcq.prompt == "わたしは りょうり（　　） すきです。"
    assert mcq.options[mcq.answer] == "が"
    fill = next(i for i in items if i.id == f"x:{FILL.id}")
    assert fill.prompt == "このへや（　　） とても ひろい です。" and fill.options[fill.answer] == "は"
    # the meaning is shown under the complete sentence, not repeated in the explanation (AC-005-17)
    assert fill.reading is not None and fill.reading.sentence is not None
    assert fill.reading.sentence.meaning_id == "Ruangan ini sangat luas."


def test_ac005_4_build_sentence_becomes_a_star_item_that_rebuilds_the_sentence():
    for row in (BUILD, BUILD_LONG):
        item = next(i for i in map_exercise_items([row]) if i.mondai == "bunpou_2")
        seq = [row.content["tokens"][k] for k in row.grading["order"]]
        assert item.build is not None and len(item.options) == 4
        slots = seq[-5:-1] if len(seq) >= 5 else seq
        assert item.options[item.answer] == slots[item.build.star]
        assert item.build.pre + "".join(slots) + item.build.post == "".join(seq) + "。"


def test_ac005_4_listen_choose_and_malformed_rows_are_not_used():
    assert map_exercise_items([LISTEN, TWO_OPTIONS]) == []


def test_ac005_4_a_build_whose_key_does_not_spell_its_sentence_is_dropped():
    wrong = ExerciseRow(
        id=uuid.uuid4(), type="build_sentence", skill="grammar",
        content={"tokens": ["公務員", "リリーさん", "ありません", "では"],
                 "translation_id": "リリーさんは 公務員では ありません。"},
        grading={"order": [1, 3, 0, 2]},
    )
    assert map_exercise_items([wrong]) == []


def test_ac005_4_options_are_shuffled_stably_and_the_key_follows(curated):
    bank_a = build_bank(curated, [], [])
    bank_b = build_bank(curated, [], [])
    for item_id, a in bank_a.by_id.items():
        b = bank_b.by_id[item_id]
        assert a.options == b.options and a.answer == b.answer
        raw = next(i for i in curated.items if i.id == item_id)
        assert a.options[a.answer] == raw.options[raw.answer]
    positions = Counter(i.answer for i in bank_a.by_id.values())
    assert len(positions) >= 3          # the key is not always in the same place


def test_ac005_4_simulation_follows_the_official_layout(curated):
    bank = build_bank(curated, derive_vocab_items(VOCAB), map_exercise_items([MCQ, FILL, BUILD]))
    items, shortfall = draw(bank, scope="simulation", seed="s1")
    assert shortfall == []
    assert Counter(i.mondai for i in items) == {m.id: m.count for m in MONDAI}
    order = [MONDAI_BY_ID[i.mondai] for i in items]
    assert [m.section for m in order] == sorted((m.section for m in order), key=["moji", "bunpou", "choukai"].index)


def test_ac005_4_passage_groups_stay_together_in_order(curated):
    items, _ = draw(build_bank(curated, [], []), scope="simulation", seed="s2")
    group = [i.id for i in items if i.group == "a-bunpou_3"]
    assert group == sorted(group) and len(group) == 4
    first = next(n for n, i in enumerate(items) if i.group == "a-bunpou_3")
    assert [i.id for i in items[first:first + 4]] == group


def test_ac005_4_a_short_pool_is_served_and_reported(curated):
    bank = build_bank(curated, [], [])
    bank.pools["moji_3"] = bank.pools["moji_3"][:4]
    items, shortfall = draw(bank, scope="simulation", seed="s3")
    assert {"mondai": "moji_3", "wanted": 6, "served": 4} in shortfall
    assert sum(i.mondai == "moji_3" for i in items) == 4


def test_ac005_13_practice_draws_from_one_mondai_or_one_section(curated):
    bank = build_bank(curated, derive_vocab_items(VOCAB), [])
    one, _ = draw(bank, scope="moji_1", seed="p")
    assert {i.mondai for i in one} == {"moji_1"} and 1 <= len(one) <= 10
    sec, _ = draw(bank, scope="choukai", seed="p")
    assert {i.mondai for i in sec} <= {"choukai_1", "choukai_2", "choukai_3", "choukai_4"} and len(sec) >= 10


def test_ac005_4_the_client_payload_never_carries_a_key(curated):
    items, _ = draw(build_bank(curated, [], []), scope="simulation", seed="s4")
    for n, item in enumerate(items):
        out = to_item_out(item, index=n, choice=None, feedback=None).model_dump()
        text = json.dumps(out, ensure_ascii=False)
        assert "answer" not in out and "explanation" not in out and item.explanation not in text
        if item.mondai in ("choukai_3", "choukai_4"):
            assert out["options"] is None and out["option_count"] == len(item.options)


def test_ac005_6_audio_only_items_speak_their_options_and_dialogues_repeat_the_question(curated):
    bank = build_bank(curated, [], [])
    c3 = bank.pools["choukai_3"][0]
    spoken = [line.text for line in audio_lines(c3)]
    assert all(any(opt in t for t in spoken) for opt in c3.options)
    c1 = bank.pools["choukai_1"][0]
    assert audio_lines(c1)[-1].text == c1.ask

"""Pure per-type grading (doc 42 §4) — no DB, no LLM (the cost guarantee). One Exercise object per
type, asserting a correct + an incorrect submission and the revealed `expected`."""
import uuid

from app.models import Exercise
from app.services.lesson_grading import grade


def _ex(type_: str, content: dict, grading: dict) -> Exercise:
    return Exercise(
        id=uuid.uuid4(), chapter_id=uuid.uuid4(), type=type_, skill="vocab",
        content=content, grading=grading, fingerprint="x", status="active", position=0,
    )


def test_mcq_index_and_option_id():
    ex = _ex(
        "mcq",
        {"sentence_id": "きょうは とても ____ です。", "ja": "きょうは とても さむい です。",
         "options": [{"id": "さむい"}, {"id": "さむく"}, {"id": "さむくて"}], "romaji": "..."},
        {"answer": 0},
    )
    assert grade(ex, {"index": 0})[0] is True
    assert grade(ex, {"index": 1})[0] is False
    assert grade(ex, {"option_id": "さむい"})[0] is True       # tolerate label form
    ok, expected = grade(ex, {"index": 0})
    assert expected["ja"] == "きょうは とても さむい です。"     # ja revealed only in the result


def test_fill_blank_tap_options():
    ex = _ex(
        "fill_blank",
        {
            "tokens": ["わたし", "は", "インドネシア人", "です"],
            "token_romaji": ["watashi", "wa", "indoneshiajin", "desu"],
            "blank_index": 1,
            "options": [{"id": "は"}, {"id": "が"}, {"id": "を"}],
            "ja": "わたしは インドネシア人 です。",
        },
        {"answer": 0},
    )
    assert grade(ex, {"index": 0})[0] is True
    assert grade(ex, {"index": 1})[0] is False


def test_fill_blank_normalized_answer_set():
    ex = _ex(
        "fill_blank",
        {"sentence_id": "わたしは インドネシア人 (____) ありません。", "ja": "..."},
        {"answer_set": ["じゃ", "では"]},
    )
    assert grade(ex, {"text": "じゃ"})[0] is True
    assert grade(ex, {"text": "では"})[0] is True
    assert grade(ex, {"text": "は"})[0] is False


def test_transform_and_translate_word():
    tr = _ex("transform", {"base": "たべる", "instruction_id": "..."}, {"answer_set": ["たべます", "食べます"]})
    assert grade(tr, {"text": "食べます"})[0] is True
    assert grade(tr, {"text": "たべる"})[0] is False
    tw = _ex("translate_word", {"prompt_id": "makanan"}, {"answer_set": ["たべもの", "食べ物"]})
    assert grade(tw, {"text": "たべもの"})[0] is True
    assert grade(tw, {"text": "みず"})[0] is False


def test_build_sentence_order():
    ex = _ex(
        "build_sentence",
        {"prompt_id": "Susun kalimat", "tokens": ["学生", "わたし", "です", "は"],
         "translation_id": "わたしは 学生です。"},
        {"order": [1, 3, 0, 2]},
    )
    assert grade(ex, {"order": [1, 3, 0, 2]})[0] is True
    assert grade(ex, {"order": [0, 1, 2, 3]})[0] is False


def test_listen_choose_order_and_token_strings():
    ex = _ex(
        "listen_choose",
        {"tokens": ["スペイン", "ご", "の"], "audio_asset_id": "a"},
        {"order": [0, 1, 2]},
    )
    assert grade(ex, {"order": [0, 1, 2]})[0] is True
    # tolerate a token-string order that matches the index order
    assert grade(ex, {"order": ["スペイン", "ご", "の"]})[0] is True
    assert grade(ex, {"order": [2, 1, 0]})[0] is False


def test_match_pairs_identity_map():
    ex = _ex(
        "match_pairs",
        {"pairs": [{"ja": "いち", "left_id": "Satu"}, {"ja": "学生", "left_id": "Mahasiswa"}]},
        {},
    )
    assert grade(ex, {"pairs": {"Satu": "いち", "Mahasiswa": "学生"}})[0] is True
    assert grade(ex, {"pairs": {"Satu": "学生", "Mahasiswa": "いち"}})[0] is False


def test_match_pairs_accepts_left_en_keys():
    ex = _ex(
        "match_pairs",
        {"pairs": [
            {"ja": "学生", "left_id": "Mahasiswa", "left_en": "Student"},
            {"ja": "会社員", "left_id": "Pegawai kantoran", "left_en": "Office worker"},
        ]},
        {},
    )
    assert grade(ex, {"pairs": {"Student": "学生", "Office worker": "会社員"}})[0] is True
    assert grade(ex, {"pairs": {"Mahasiswa": "学生", "Pegawai kantoran": "会社員"}})[0] is True


def test_speak_repeat_kana_normalized():
    ex = _ex(
        "speak_repeat",
        {"ja": "がくせいです", "romaji": "gakusei desu"},
        {"expected": "がくせいです"},
    )
    assert grade(ex, None, spoken_text="ガクセイデス。")[0] is True   # katakana + punct tolerant
    assert grade(ex, None, spoken_text="がくせいでず")[0] is True     # ≥80% similar → passes (one slip)
    assert grade(ex, None, spoken_text="せんせいです")[0] is False    # too different
    _, expected = grade(ex, None, spoken_text="がくせいです")
    assert expected["ratio"] == 1.0                                   # similarity surfaced for the UI

"""Word-bank scramble for build_sentence / listen_choose (identity grading.order → shuffled tiles)."""
from app.services.exercise_validate import scramble_word_bank


def test_scrambles_identity_order():
    content = {
        "tokens": ["これ", "は", "わたし", "の", "くるま", "です"],
        "token_romaji": ["kore", "wa", "watashi", "no", "kuruma", "desu"],
    }
    grading = {"order": [0, 1, 2, 3, 4, 5]}
    new_c, new_g = scramble_word_bank(content, grading)
    assert new_c["tokens"] != content["tokens"]
    assert new_g["order"] != [0, 1, 2, 3, 4, 5]
    old_sentence = [content["tokens"][i] for i in grading["order"]]
    new_sentence = [new_c["tokens"][i] for i in new_g["order"]]
    assert old_sentence == new_sentence
    assert len(new_c["token_romaji"]) == len(content["token_romaji"])


def test_leaves_non_identity_order():
    content = {"tokens": ["学生", "わたし", "です", "は"]}
    grading = {"order": [1, 3, 0, 2]}
    new_c, new_g = scramble_word_bank(content, grading)
    assert new_c == content
    assert new_g == grading

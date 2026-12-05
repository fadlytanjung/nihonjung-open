"""Unit tests for the generated-exercise validation gate (doc 39 §4)."""
from app.services.exercise_validate import has_japanese, repair_improved_item, validate_exercise


def _scmcq(stem, opts, answer=0):
    """A sentence-completion mcq: a Japanese stem with a blank + Japanese options (rule 5)."""
    return {"sentence_id": stem, "options": [{"id": o} for o in opts]}, {"answer": answer}


def test_mcq_valid_and_invalid():
    content, grading = _scmcq("わたしは 学生 ____ です。", ["じゃ", "では"])
    assert validate_exercise("mcq", content, grading) == []
    # <2 options
    assert validate_exercise("mcq", {"sentence_id": "本 ____", "options": [{"id": "A"}]}, {"answer": 0})
    # answer index out of range
    c, _ = _scmcq("本 ____ です。", ["A", "B"])
    assert validate_exercise("mcq", c, {"answer": 9})
    # no answer
    assert validate_exercise("mcq", c, {})


def test_mcq_rejects_translation_meta_stem():
    # pure translation/trivia question (no Japanese sentence + blank) must be rejected (rule 2/5)
    errs = validate_exercise(
        "mcq", {"stem_id": "Apa bahasa Jepang dari 'Guru'?", "options": [{"id": "A"}, {"id": "B"}]},
        {"answer": 0},
    )
    assert any("Japanese sentence" in e for e in errs)


def test_mcq_rejects_japanese_without_blank():
    errs = validate_exercise(
        "mcq", {"sentence_id": "わたしは 学生 です。", "options": [{"id": "A"}, {"id": "B"}]},
        {"answer": 0},
    )
    assert any("blank" in e for e in errs)


def test_rejects_learner_facing_placeholders():
    # KB1/KB2 grammar shorthand must never reach a learner-facing JA field (rule 1)
    assert validate_exercise(
        "fill_blank", {"sentence_id": "KB1 は KB2 です。"}, {"answer_set": ["は"]},
    )
    assert validate_exercise(
        "build_sentence", {"tokens": ["KB", "は", "です"]}, {"order": [0, 1, 2]},
    )
    assert validate_exercise(
        "speak_repeat", {"ja": "これは KK です。"}, {"expected": ["x"]},
    )
    # a clean real-Japanese item passes the placeholder gate
    assert validate_exercise(
        "fill_blank", {"sentence_id": "わたしは 学生 ____ です。"}, {"answer_set": ["じゃ"]},
    ) == []


def test_build_sentence_needs_tokens_and_order():
    assert validate_exercise(
        "build_sentence", {"tokens": ["A", "B", "C"]}, {"order": [0, 1, 2]}
    ) == []
    assert validate_exercise("build_sentence", {"tokens": ["A"]}, {"order": [0]})  # <2 tokens


def test_listen_choose_requires_audio():
    errs = validate_exercise(
        "listen_choose", {"tokens": ["A", "B"]}, {"order": [0, 1]}
    )
    assert any("audio" in e for e in errs)
    assert validate_exercise(
        "listen_choose", {"tokens": ["A", "B"], "audio_asset_id": "x"}, {"order": [0, 1]}
    ) == []


def test_translate_and_speak():
    assert validate_exercise("translate_word", {}, {"answer_set": ["みず"]}) == []
    assert validate_exercise("translate_word", {}, {})  # no answer
    assert validate_exercise("speak_repeat", {"ja": "みず"}, {"expected": ["みず"]}) == []
    assert validate_exercise("speak_repeat", {"ja": "water"}, {"expected": ["みず"]})  # no JA


def test_match_pairs_rejects_meta_and_quoted_pairs():
    bad_meta = {
        "pairs": [
            {"ja": "本", "left_id": "Match the Japanese words to their Indonesian meanings"},
            {"ja": "水", "left_id": "Buku"},
        ],
    }
    assert any("meta" in e or "gloss" in e for e in validate_exercise("match_pairs", bad_meta, {}))

    quoted = {
        "pairs": [
            {"ja": '"reading materials"', "left_id": "Bahan bacaan"},
            {"ja": "水", "left_id": "Air"},
        ],
    }
    assert any("quoted" in e for e in validate_exercise("match_pairs", quoted, {}))

    ok = {
        "pairs": [
            {"ja": "本", "left_id": "Buku", "left_en": "Book"},
            {"ja": "水", "left_id": "Air", "left_en": "Water"},
        ],
    }
    assert validate_exercise("match_pairs", ok, {}) == []


def test_explanation_rejects_meta_blurb():
    errs = validate_exercise(
        "mcq",
        {"tokens": ["きょう", "は", "さむい"], "blank_index": 2, "options": [{"id": "さむい"}, {"id": "あつい"}]},
        {"answer": 0},
        explanation_id=(
            "Vocabulary matching. Match the Japanese words to their Indonesian meanings. "
            "These are common nouns for reading materials."
        ),
        explanation_romaji="",
    )
    assert any("meta blurb" in e for e in errs)


def test_romaji_required_when_explanation_has_japanese():
    content, grading = _scmcq("本 は ____ です。", ["A", "B"])
    errs = validate_exercise(
        "mcq", content, grading,
        explanation_id="本 berarti buku", explanation_romaji=None,
    )
    assert any("romaji" in e for e in errs)
    assert validate_exercise(
        "mcq", content, grading,
        explanation_id="本 berarti buku", explanation_romaji="hon berarti buku",
    ) == []


def test_has_japanese():
    assert has_japanese("これは本です") and not has_japanese("just latin")


def test_unknown_type():
    assert validate_exercise("nonsense", {}, {})


def test_repair_fill_blank_syncs_ja_from_answer():
    content = {"sentence_id": "ロビは ____ です。", "ja": "stale"}
    grading = {"answer_set": ["どこ"]}
    c, _g = repair_improved_item("fill_blank", content, grading)
    assert validate_exercise("fill_blank", c, _g) == []


def test_repair_fill_blank_tokens_shape():
    content = {
        "tokens": ["ロビ", "は", "どこ", "です", "。"],
        "token_romaji": ["robi", "wa", "doko", "desu", ""],
        "blank_index": 2,
        "options": [{"id": "どこ"}, {"id": "なに"}, {"id": "だれ"}],
        "ja": "ロビはどこです。",
    }
    grading = {"answer": 0}
    c, g = repair_improved_item("fill_blank", content, grading)
    assert validate_exercise("fill_blank", c, g) == []

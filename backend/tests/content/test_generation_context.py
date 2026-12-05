"""Compact CSV + relevance filter for generation prompts."""
from app.schemas.exercise import GeneratedExerciseAuthor
from app.services.generation_context import (
    VocabPack,
    compact_exercise_line,
    exercise_text_blob,
    format_exercises_csv,
    format_vocab_csv,
    vocab_pack_for_explain,
)


def _fill_blank() -> GeneratedExerciseAuthor:
    return GeneratedExerciseAuthor(
        type="fill_blank",
        skill="grammar",
        difficulty=2,
        content={
            "tokens": ["わたし", "は", "がくせい", "です"],
            "blank_index": 1,
            "options": [{"id": "は"}, {"id": "が"}],
            "meaning_id": "Saya mahasiswa.",
        },
        grading={"answer": 0},
        evidence_chunk_ids=["c1"],
    )


def test_compact_exercise_line_pipe_format():
    line = compact_exercise_line(0, _fill_blank())
    assert line.startswith("0|fill_blank|")
    assert "は" in line
    assert "blank=1" in line


def test_format_exercises_csv_header():
    csv = format_exercises_csv([_fill_blank()])
    assert csv.startswith("# idx|type|question|answer|extra")
    assert "fill_blank" in csv


def test_format_vocab_csv_compact():
    pack = VocabPack(
        ({"surface": "学生", "reading": "がくせい", "gloss_id": "mahasiswa", "gloss_en": "student"},),
        ({"ja": "わたしは学生です", "gloss_id": "Saya mahasiswa", "gloss_en": None, "kanji_char": "学"},),
    )
    out = format_vocab_csv(pack)
    assert "# vocab|surface|reading|gloss_id|gloss_en" in out
    assert "学生|がくせい|mahasiswa|student" in out
    assert "# examples|ja|gloss_id|gloss_en" in out


def test_vocab_relevance_prefers_matching_surface():
    pack = VocabPack(
        (
            {"surface": "zzz", "reading": "zzz", "gloss_id": "x", "gloss_en": None},
            {"surface": "がくせい", "reading": "gakusei", "gloss_id": "mahasiswa", "gloss_en": "student"},
        ),
        (),
    )
    draft = [_fill_blank()]
    picked = vocab_pack_for_explain(pack, draft)
    assert picked.vocab[0]["surface"] == "がくせい"


def test_exercise_text_blob_collects_tokens():
    blob = exercise_text_blob(_fill_blank())
    assert "がくせい" in blob
    assert "わたし" in blob

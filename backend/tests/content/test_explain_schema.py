"""Explain-agent schema: explanation_en required only when EN is a served language (doc 38 §5.1).

Regression guard: when `explanation_en` was optional on bilingual runs, structured-output models
silently omitted it and the validator dropped every item ('missing explanation_en') → 0 created."""
from app.schemas.exercise import (
    GeneratedChapterExplain,
    GeneratedChapterExplainEN,
    chapter_explain_schema,
)


def _item_type(chapter_schema):
    """The per-exercise model inside `exercises: list[...]`."""
    return chapter_schema.model_fields["exercises"].annotation.__args__[0]


def test_mono_keeps_explanation_en_optional():
    schema = chapter_explain_schema(False)
    assert schema is GeneratedChapterExplain
    assert not _item_type(schema).model_fields["explanation_en"].is_required()


def test_bilingual_requires_explanation_en():
    schema = chapter_explain_schema(True)
    assert schema is GeneratedChapterExplainEN
    item = _item_type(schema)
    assert item.model_fields["explanation_en"].is_required()
    assert item.model_fields["explanation_id"].is_required()  # mandatory lang unchanged

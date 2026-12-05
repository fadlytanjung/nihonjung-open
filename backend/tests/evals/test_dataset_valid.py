"""The eval dataset is well-formed — checked in the gated suite, with no key and no network
(docs/15 §4). An eval suite that only validates itself when someone has credentials breaks
silently."""
import importlib.util

import pytest

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("yaml") is None, reason="the `evals` dependency group is not installed"
)


def test_kanji_explain_dataset_loads_and_is_internally_consistent():
    from evals.goldens import load

    goldens = load()
    assert len(goldens) >= 16
    assert {g.ui_lang for g in goldens} == {"id", "en"}
    for g in goldens:
        f = g.facts
        assert len(f.char) == 1, f"{g.name}: char must be one glyph"
        assert f.on_yomi or f.kun_yomi, f"{g.name}: a case needs at least one reading"
        assert f.meaning_id or f.meaning_en, f"{g.name}: a case needs a meaning"
        for c in f.compounds:
            assert f.char in c.surface, f"{g.name}: compound {c.surface} does not contain {f.char}"
            assert c.reading and (c.gloss_id or c.gloss_en), f"{g.name}: compound {c.surface} is incomplete"
        assert g.rubric.criteria and 0 < g.rubric.threshold <= 1


def test_translator_dataset_loads_and_is_internally_consistent():
    from evals.translator_cases import load

    cases = load()  # raises on a bad direction, a misplaced register, or a duplicate name
    assert len(cases) >= 20
    assert {(c.source, c.target) for c in cases} >= {("id", "ja"), ("en", "ja"), ("ja", "id"), ("ja", "en")}
    for c in cases:
        assert c.text.strip() and c.reference.strip(), c.name
        assert c.expect.contains, f"{c.name}: a case needs at least one fact to check"
        assert all(group for group in c.expect.contains), c.name

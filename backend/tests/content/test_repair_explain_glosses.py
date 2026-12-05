"""The decision rule of the gloss repair script — spec 001 follow-up. Pure, no DB, no model."""
from scripts.repair_explain_glosses import RepairItem, plan_change


def _row(gloss_id, gloss_en):
    return {"surface": "外食", "reading": "がいしょく", "gloss_id": gloss_id, "gloss_en": gloss_en}


def test_indonesian_in_the_english_column_is_moved_and_translated():
    new = plan_change(_row(None, "Makan di luar"), RepairItem(n=0, lang="id", en="eating out"))
    assert new == {"gloss_id": "Makan di luar", "gloss_en": "eating out"}


def test_an_existing_indonesian_gloss_is_never_overwritten():
    new = plan_change(_row("Makan di luar rumah", "Makan di luar"), RepairItem(n=0, lang="id", en="eating out"))
    assert new == {"gloss_id": "Makan di luar rumah", "gloss_en": "eating out"}


def test_english_and_same_spelling_rows_are_left_alone():
    assert plan_change(_row(None, "price"), RepairItem(n=0, lang="en", en="price")) is None
    assert plan_change(_row("Yen", "Yen"), RepairItem(n=0, lang="same", en="yen")) is None
    assert plan_change(_row(None, "price"), RepairItem(n=0, lang="en", en="cost")) is None  # not ours to restyle


def test_an_empty_or_unchanged_translation_changes_nothing():
    assert plan_change(_row(None, "Museum"), RepairItem(n=0, lang="id", en="")) is None
    assert plan_change(_row(None, "Museum"), RepairItem(n=0, lang="id", en="museum")) is None

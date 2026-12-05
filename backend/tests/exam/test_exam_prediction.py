"""Score prediction — spec 005, AC-005-10/11. Tested code, injected clock, no model."""
from datetime import UTC, datetime, timedelta

import pytest

from app.services.exam_layout import MONDAI
from app.services.exam_prediction import (
    HALF_LIFE_DAYS,
    MAX_ANSWERS,
    MIN_ITEMS,
    AnswerRecord,
    answer_weight,
    predict,
)
from app.services.exam_scoring import LANGUAGE_MAX, LISTENING_MAX

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)
LANG_MONDAI = ["moji_1", "bunpou_1", "dokkai_4"]


def answers(mondai: list[str], n: int, ok: bool, *, mode="simulation", age_days=0.0) -> list[AnswerRecord]:
    at = NOW - timedelta(days=age_days)
    return [AnswerRecord(mondai=mondai[k % len(mondai)], correct=ok, mode=mode, answered_at=at) for k in range(n)]


def test_ac005_10_weights_double_simulations_and_halve_every_three_days():
    assert answer_weight("simulation", 0) == 2 * answer_weight("practice", 0)
    assert answer_weight("practice", HALF_LIFE_DAYS) == pytest.approx(answer_weight("practice", 0) / 2)


@pytest.mark.parametrize(("n", "enough"), [(MIN_ITEMS - 1, False), (MIN_ITEMS, True), (MIN_ITEMS + 1, True)])
def test_ac005_11_a_section_needs_fifteen_answered_items(n, enough):
    p = predict(answers(LANG_MONDAI, n, True) + answers(["choukai_1"], n, True), now=NOW)
    assert (p.language is not None) is enough and (p.listening is not None) is enough
    assert (p.total is not None) is enough and (p.pass_likelihood is not None) is enough
    assert p.answered == {"language": n, "listening": n} and p.min_items == MIN_ITEMS == 15


def test_ac005_11_language_needs_every_group_answered():
    p = predict(answers(["moji_1", "moji_2"], 40, True), now=NOW)
    assert p.language is None and p.answered["language"] == 40


def test_ac005_10_all_right_predicts_near_full_marks_and_a_likely_pass():
    p = predict(answers(LANG_MONDAI, 120, True) + answers(["choukai_1"], 60, True), now=NOW)
    assert p.language.low <= p.language.estimate <= p.language.high == LANGUAGE_MAX
    assert p.language.estimate >= LANGUAGE_MAX * 0.95
    assert p.listening.high == LISTENING_MAX and p.pass_likelihood > 0.95


def test_ac005_10_all_wrong_predicts_zero_and_an_unlikely_pass():
    p = predict(answers(LANG_MONDAI, 120, False) + answers(["choukai_1"], 60, False), now=NOW)
    assert p.language.low == 0 and p.language.estimate <= 5 and p.pass_likelihood < 0.01


def _mixed(n: int) -> list[AnswerRecord]:
    return (answers(LANG_MONDAI, n // 2, True) + answers(LANG_MONDAI, n - n // 2, False)
            + answers(["choukai_1"], n // 2, True) + answers(["choukai_1"], n - n // 2, False))


def test_ac005_10_more_answers_give_a_narrower_range():
    few, many = predict(_mixed(30), now=NOW), predict(_mixed(150), now=NOW)
    assert many.language.high - many.language.low < few.language.high - few.language.low


def test_ac005_10_recent_answers_count_more_than_old_ones():
    old_wrong_new_right = answers(LANG_MONDAI, 30, False, age_days=9) + answers(LANG_MONDAI, 30, True)
    p = predict(old_wrong_new_right, now=NOW)
    assert p.language.estimate > LANGUAGE_MAX / 2


def test_ac005_10_simulations_count_more_than_practice():
    p = predict(answers(LANG_MONDAI, 30, True, mode="simulation")
                + answers(LANG_MONDAI, 30, False, mode="practice"), now=NOW)
    assert p.language.estimate > LANGUAGE_MAX / 2


def test_ac005_10_only_the_latest_answers_count():
    latest = answers(LANG_MONDAI, MAX_ANSWERS, True)
    older = answers(LANG_MONDAI, 500, False, age_days=1)
    assert predict(latest + older, now=NOW).language == predict(latest, now=NOW).language


def test_ac005_10_total_adds_the_sections_and_the_range_stays_inside_bounds():
    p = predict(_mixed(80), now=NOW)
    assert abs(p.total.estimate - (p.language.estimate + p.listening.estimate)) <= 1
    for sec in (p.language, p.listening, p.total):
        assert 0 <= sec.low <= sec.estimate <= sec.high <= sec.max
    assert {m.group for m in MONDAI} >= {"moji", "bunpou", "dokkai", "choukai"}

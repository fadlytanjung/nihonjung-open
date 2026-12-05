"""Grading — spec 005, AC-005-7/8. Scores come from tested code: 言語知識・読解 0–120 (moji, bunpou,
dokkai weighted), 聴解 0–60, total 0–180, pass marks 38 / 19 / 80, all three needed to pass."""
import random

import pytest

from app.services.exam_layout import MONDAI, MONDAI_BY_ID
from app.services.exam_scoring import (
    GROUP_POINTS,
    LANGUAGE_MAX,
    LANGUAGE_PASS,
    LISTENING_MAX,
    LISTENING_PASS,
    TOTAL_PASS,
    score,
    section_result,
)


def full_exam(correct_by_group: dict[str, bool]) -> list[tuple[str, bool]]:
    """One answer per official item, right or wrong by scoring group."""
    return [(m.id, correct_by_group[m.group]) for m in MONDAI for _ in range(m.count)]


ALL = {"moji": True, "bunpou": True, "dokkai": True, "choukai": True}
NONE = dict.fromkeys(ALL, False)


def test_ac005_7_all_correct_is_full_marks_and_a_pass():
    r = score(full_exam(ALL))
    assert (r.scores.language.score, r.scores.listening.score, r.scores.total.score) == (
        LANGUAGE_MAX, LISTENING_MAX, LANGUAGE_MAX + LISTENING_MAX)
    assert r.passed is True


def test_ac005_7_all_wrong_is_zero_and_a_fail():
    r = score(full_exam(NONE))
    assert r.scores.total.score == 0 and r.passed is False


def test_ac005_7_language_weights_moji_bunpou_dokkai():
    r = score(full_exam({**NONE, "moji": True, "choukai": True}))
    assert r.scores.language.score == GROUP_POINTS["moji"]
    r = score(full_exam({**NONE, "bunpou": True, "dokkai": True}))
    assert r.scores.language.score == GROUP_POINTS["bunpou"] + GROUP_POINTS["dokkai"]
    assert sum(GROUP_POINTS.values()) == LANGUAGE_MAX


@pytest.mark.parametrize(
    ("points", "maximum", "mark"),
    [(LANGUAGE_PASS, LANGUAGE_MAX, LANGUAGE_PASS), (LISTENING_PASS, LISTENING_MAX, LISTENING_PASS),
     (TOTAL_PASS, LANGUAGE_MAX + LISTENING_MAX, TOTAL_PASS)],
)
def test_ac005_7_pass_marks_at_below_and_above_the_boundary(points, maximum, mark):
    assert section_result(points - 1, maximum, mark).passed is False
    assert section_result(points, maximum, mark).passed is True
    assert section_result(points + 1, maximum, mark).passed is True
    assert (LANGUAGE_PASS, LISTENING_PASS, TOTAL_PASS) == (38, 19, 80)


def test_ac005_7_a_section_below_its_minimum_fails_even_when_the_total_passes():
    r = score(full_exam({**NONE, "dokkai": True, "choukai": True}))
    assert r.scores.total.passed is True and r.scores.language.passed is False
    assert r.passed is False


def test_ac005_7_scores_scale_on_the_items_served():
    served = [("moji_1", True)] * 3 + [("bunpou_1", True)] * 2 + [("dokkai_4", False)] + [("choukai_1", True)]
    r = score(served)
    expected = GROUP_POINTS["moji"] + GROUP_POINTS["bunpou"]
    assert r.scores.language.score == expected and r.scores.listening.score == LISTENING_MAX


def test_ac005_7_practice_that_misses_a_group_has_no_language_or_total_score():
    r = score([("choukai_2", True), ("choukai_2", False)])
    assert r.scores.language is None and r.scores.total is None and r.passed is None
    assert r.scores.listening.score == round(LISTENING_MAX / 2)


def test_ac005_8_breakdown_per_mondai_and_the_three_weakest():
    graded = (
        [("moji_1", True)] * 7
        + [("moji_2", False)] * 5
        + [("bunpou_1", True)] * 3 + [("bunpou_1", False)] * 6
        + [("choukai_1", True)] * 6 + [("choukai_1", False)]
        + [("choukai_4", False)] * 2 + [("choukai_4", True)] * 4
    )
    r = score(graded)
    stats = {s.mondai: (s.correct, s.total) for s in r.by_mondai}
    assert stats == {"moji_1": (7, 7), "moji_2": (0, 5), "bunpou_1": (3, 9), "choukai_1": (6, 7), "choukai_4": (4, 6)}
    assert [s.mondai for s in r.by_mondai] == [m.id for m in MONDAI if m.id in stats]
    assert r.weakest == ["moji_2", "bunpou_1", "choukai_4"]
    assert MONDAI_BY_ID["moji_2"].kind in next(s.title for s in r.by_mondai if s.mondai == "moji_2")


def test_ac005_8_a_perfect_mondai_is_never_listed_as_weak():
    assert score(full_exam(ALL)).weakest == []


def test_ac005_7_order_does_not_matter_and_one_more_right_answer_never_lowers_a_score():
    rng = random.Random(5)
    for _ in range(50):
        graded = [(m.id, rng.random() < 0.6) for m in MONDAI for _ in range(m.count)]
        shuffled = graded[:]
        rng.shuffle(shuffled)
        assert score(graded) == score(shuffled)
        wrong = [k for k, (_, ok) in enumerate(graded) if not ok]
        if wrong:
            better = graded[:]
            better[wrong[0]] = (graded[wrong[0]][0], True)
            assert score(better).scores.total.score >= score(graded).scores.total.score

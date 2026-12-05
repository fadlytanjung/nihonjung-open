"""Exam grading (spec 005, AC-005-7/8). Pure, deterministic, no model.

JLPT N5 reports 言語知識（文字・語彙・文法）・読解 on 0–120 and 聴解 on 0–60; a learner passes with
a total of 80 or more AND at least 38 and 19 in the two sections. The official scaled scoring is
not public, so this is an estimate: within 言語知識・読解 the groups are weighted 40 / 30 / 30 %
(文字・語彙 / 文法 / 読解) and every item in a group counts the same; 聴解 counts every item the
same. Accuracy is taken over the items actually served, so a short bank scales instead of
penalising.
"""
from collections import defaultdict
from collections.abc import Iterable

from app.schemas.exam import Grade, MondaiStat, Scores, SectionScore
from app.services.exam_layout import MONDAI, MONDAI_BY_ID

LANGUAGE_MAX = 120
LISTENING_MAX = 60
LANGUAGE_PASS = 38
LISTENING_PASS = 19
TOTAL_PASS = 80
GROUP_POINTS = {"moji": 48, "bunpou": 36, "dokkai": 36}  # 40 / 30 / 30 % of 言語知識・読解
WEAKEST = 3


def half_up(x: float) -> int:
    return int(x + 0.5)


def section_result(points: int, maximum: int, mark: int) -> SectionScore:
    return SectionScore(score=points, max=maximum, pass_mark=mark, passed=points >= mark)


def language_points(accuracy: dict[str, float]) -> float | None:
    """Weighted 言語知識・読解 points from per-group accuracy; None unless all three groups are present."""
    if not all(g in accuracy for g in GROUP_POINTS):
        return None
    return sum(GROUP_POINTS[g] * accuracy[g] for g in GROUP_POINTS)


def score(graded: Iterable[tuple[str, bool]]) -> Grade:
    """`graded` = (mondai, correct) per served item; a blank item counts as wrong."""
    right: dict[str, int] = defaultdict(int)
    seen: dict[str, int] = defaultdict(int)
    for mondai, ok in graded:
        seen[mondai] += 1
        right[mondai] += int(ok)

    group_right: dict[str, int] = defaultdict(int)
    group_seen: dict[str, int] = defaultdict(int)
    for mondai, n in seen.items():
        g = MONDAI_BY_ID[mondai].group
        group_seen[g] += n
        group_right[g] += right[mondai]
    accuracy = {g: group_right[g] / n for g, n in group_seen.items()}

    lang_pts = language_points(accuracy)
    language = None if lang_pts is None else section_result(half_up(lang_pts), LANGUAGE_MAX, LANGUAGE_PASS)
    listening = (
        section_result(half_up(LISTENING_MAX * accuracy["choukai"]), LISTENING_MAX, LISTENING_PASS)
        if "choukai" in accuracy else None
    )
    total = (
        section_result(language.score + listening.score, LANGUAGE_MAX + LISTENING_MAX, TOTAL_PASS)
        if language and listening else None
    )
    passed = None if total is None else bool(total.passed and language and language.passed
                                              and listening and listening.passed)

    by_mondai = [
        MondaiStat(mondai=m.id, title=f"{m.title} {m.kind}", correct=right[m.id], total=seen[m.id])
        for m in MONDAI if seen.get(m.id)
    ]
    weak = sorted(
        (s for s in by_mondai if s.correct < s.total),
        key=lambda s: (s.correct / s.total, [m.id for m in MONDAI].index(s.mondai)),
    )
    return Grade(
        scores=Scores(language=language, listening=listening, total=total),
        passed=passed,
        by_mondai=by_mondai,
        weakest=[s.mondai for s in weak[:WEAKEST]],
    )

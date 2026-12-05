"""Score prediction (spec 005, AC-005-10/11). Pure, deterministic, injected clock, no model.

From the learner's latest `MAX_ANSWERS` graded answers:
- each answer weighs `2` in a simulation and `1` in practice, halved every `HALF_LIFE_DAYS`;
- per scoring group, weighted accuracy p and an effective sample size n = (Σw)² / Σw²;
- section estimate = the grading weights of `exam_scoring` applied to p;
- 80 % range = estimate ± 1.28 standard errors, where each group's variance is p̃(1−p̃)/n with
  p̃ = (n·p + 1)/(n + 2) so a perfect streak still has some doubt;
- pass likelihood = P(言語知識・読解 ≥ 38) · P(聴解 ≥ 19) · P(total ≥ 80), each from a normal
  approximation with a half-point continuity correction. The product treats the three as
  independent, which makes it a cautious figure.
A section needs `MIN_ITEMS` answered items (and, for 言語知識・読解, every group) or it reports
"not enough data" (None). JLPT scaled scoring is not public: this is labelled an estimate.
"""
import math
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from app.schemas.exam import PredictedSection, Prediction
from app.services.exam_layout import MONDAI_BY_ID
from app.services.exam_scoring import (
    GROUP_POINTS,
    LANGUAGE_MAX,
    LANGUAGE_PASS,
    LISTENING_MAX,
    LISTENING_PASS,
    TOTAL_PASS,
    half_up,
)

MIN_ITEMS = 15
MAX_ANSWERS = 200
HALF_LIFE_DAYS = 3.0
SIMULATION_WEIGHT = 2.0
Z80 = 1.2816  # two-sided 80 % normal interval


@dataclass(frozen=True)
class AnswerRecord:
    mondai: str
    correct: bool
    mode: str  # simulation | practice
    answered_at: datetime


@dataclass(frozen=True)
class _Group:
    p: float      # weighted accuracy
    var: float    # variance of p
    count: int    # raw answers


def answer_weight(mode: str, age_days: float) -> float:
    base = SIMULATION_WEIGHT if mode == "simulation" else 1.0
    return base * 0.5 ** (max(0.0, age_days) / HALF_LIFE_DAYS)


def _phi(z: float) -> float:
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def _p_at_least(mark: int, mean: float, se: float) -> float:
    if se <= 0:
        return 1.0 if mean >= mark - 0.5 else 0.0
    return 1.0 - _phi((mark - 0.5 - mean) / se)


def _section(mean: float, se: float, maximum: int, mark: int) -> PredictedSection:
    low = max(0.0, mean - Z80 * se)
    high = min(float(maximum), mean + Z80 * se)
    return PredictedSection(estimate=half_up(mean), low=half_up(low), high=half_up(high), max=maximum, pass_mark=mark)


def predict(records: Iterable[AnswerRecord], *, now: datetime) -> Prediction:
    latest = sorted(records, key=lambda r: r.answered_at, reverse=True)[:MAX_ANSWERS]
    sw: dict[str, float] = defaultdict(float)
    swc: dict[str, float] = defaultdict(float)
    sw2: dict[str, float] = defaultdict(float)
    count: dict[str, int] = defaultdict(int)
    for r in latest:
        g: str = MONDAI_BY_ID[r.mondai].group
        w = answer_weight(r.mode, (now - r.answered_at).total_seconds() / 86400)
        sw[g] += w
        swc[g] += w * r.correct
        sw2[g] += w * w
        count[g] += 1
    groups: dict[str, _Group] = {}
    for grp, total_w in sw.items():
        if total_w <= 0:
            continue
        p = swc[grp] / total_w
        n = total_w * total_w / sw2[grp]
        smooth = (n * p + 1) / (n + 2)
        groups[grp] = _Group(p=p, var=smooth * (1 - smooth) / n, count=count[grp])

    answered = {
        "language": sum(count[g] for g in GROUP_POINTS),
        "listening": count["choukai"],
    }
    language = listening = total = None
    lang_mean = lang_se = listen_mean = listen_se = 0.0
    if answered["language"] >= MIN_ITEMS and all(g in groups for g in GROUP_POINTS):
        lang_mean = sum(GROUP_POINTS[g] * groups[g].p for g in GROUP_POINTS)
        lang_se = math.sqrt(sum(GROUP_POINTS[g] ** 2 * groups[g].var for g in GROUP_POINTS))
        language = _section(lang_mean, lang_se, LANGUAGE_MAX, LANGUAGE_PASS)
    if answered["listening"] >= MIN_ITEMS and "choukai" in groups:
        listen_mean = LISTENING_MAX * groups["choukai"].p
        listen_se = LISTENING_MAX * math.sqrt(groups["choukai"].var)
        listening = _section(listen_mean, listen_se, LISTENING_MAX, LISTENING_PASS)
    likelihood = None
    if language and listening:
        total_mean, total_se = lang_mean + listen_mean, math.hypot(lang_se, listen_se)
        total = _section(total_mean, total_se, LANGUAGE_MAX + LISTENING_MAX, TOTAL_PASS)
        likelihood = round(
            _p_at_least(LANGUAGE_PASS, lang_mean, lang_se)
            * _p_at_least(LISTENING_PASS, listen_mean, listen_se)
            * _p_at_least(TOTAL_PASS, total_mean, total_se),
            3,
        )
    return Prediction(min_items=MIN_ITEMS, answered=answered, language=language, listening=listening,
                      total=total, pass_likelihood=likelihood)

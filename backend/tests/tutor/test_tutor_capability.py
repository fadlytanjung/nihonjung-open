"""Capability detection, hysteresis, and director plan (doc 47 §4-§5)."""
from app.schemas.tutor import LiveSignal
from app.services import tutor_capability as cap


def test_ja_ratio():
    assert cap.ja_ratio("おはよう") == 1.0
    assert cap.ja_ratio("hello") == 0.0
    assert 0.4 < cap.ja_ratio("おはよう today") < 0.5  # 4 ja / 9 letters
    assert cap.ja_ratio("...") == 0.0  # no letters


def test_placement_new_vs_existing():
    new = cap.Profile(kanji_known=0, is_new=True)
    assert cap.placement_from(new, "developing")["source"] == "self_report"
    assert cap.placement_from(new, None)["source"] == "default"
    existing = cap.Profile(kanji_known=120, is_new=False)
    assert cap.placement_from(existing, None)["source"] == "profile"


def test_resolve_level_cold_start():
    new = cap.Profile(0, True)
    assert cap.resolve_level(new, {}, {"source": "default"}) == "beginner"
    assert cap.resolve_level(new, {}, {"self_report": "developing"}) == "developing"
    assert cap.resolve_level(cap.Profile(300, False), {}, {}) == "confident"
    assert cap.resolve_level(cap.Profile(120, False), {}, {}) == "developing"


def test_resolve_level_no_whiplash_under_3_turns():
    live: LiveSignal = {"turns": 1, "ja_ratio": 0.9, "error_rate": 0.0, "mean_len": 30, "stall_rate": 0.0}
    assert cap.resolve_level(cap.Profile(0, True), live, {}) == "beginner"


def test_resolve_level_adapts_with_evidence():
    strong: LiveSignal = {"turns": 4, "ja_ratio": 0.9, "error_rate": 0.05, "mean_len": 20, "stall_rate": 0.0}
    assert cap.resolve_level(cap.Profile(0, True), strong, {"self_report": "beginner"}) == "developing"
    struggle: LiveSignal = {"turns": 4, "ja_ratio": 0.1, "error_rate": 0.5, "mean_len": 3, "stall_rate": 0.6}
    assert cap.resolve_level(cap.Profile(300, False), struggle, {}) == "developing"  # eased down from confident


def test_commit_level_hysteresis():
    lvl, pend = cap.commit_level("beginner", "developing", {"cand": None, "n": 0})
    assert lvl == "beginner" and pend == {"cand": "developing", "n": 1}  # 1st proposal holds
    lvl, pend = cap.commit_level("beginner", "developing", pend)
    assert lvl == "developing" and pend["cand"] is None  # 2nd consecutive commits
    lvl, pend = cap.commit_level("developing", "developing", {"cand": "beginner", "n": 1})
    assert lvl == "developing" and pend == {"cand": None, "n": 0}  # target==current clears


def test_plan_for():
    # Free talk is no longer a blank slate — it gets the gentle getting-to-know-you ladder so the
    # tutor always has a next topic and never dead-ends (doc 47 §5.1).
    assert cap.plan_for(None, None) == cap.FREE_TALK_PLAN
    assert cap.plan_for("free_talk", None) == cap.FREE_TALK_PLAN
    assert cap.plan_for(None, None) is not cap.FREE_TALK_PLAN  # a copy, not the shared module list
    assert cap.plan_for("combini", None)[0] == "greet the clerk"
    assert cap.plan_for("lesson_review", ["〜たいです", "〜てください"]) == ["use 〜たいです", "use 〜てください"]

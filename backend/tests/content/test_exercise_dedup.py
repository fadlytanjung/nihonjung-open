"""Unit tests for exercise de-duplication (doc 39 §6) — the guard against re-uploading/re-running."""
from app.services.exercise_dedup import (
    canonical_text,
    classify,
    fingerprint,
    plan_dedup,
    similarity,
)


def _mcq(stem, opts):
    return ("mcq", {"stem_id": stem, "options": [{"id": o} for o in opts]})


def test_fingerprint_is_order_independent():
    a = fingerprint(*_mcq("Apa arti 本?", ["Buku", "Air", "Koran"]))
    b = fingerprint(*_mcq("Apa arti 本?", ["Koran", "Buku", "Air"]))   # options reordered
    assert a == b
    # a different stem → different fingerprint
    assert a != fingerprint(*_mcq("Apa arti 水?", ["Buku", "Air", "Koran"]))


def test_similarity_bounds():
    assert similarity("abc", "abc") == 1.0
    assert similarity("the quick brown fox", "the quick brown fax") >= 0.9
    assert similarity("totally different", "xxxxxxxxxxxxxxxx") < 0.5


def test_classify_exact_near_new():
    existing = [canonical_text(*_mcq("Apa arti 本?", ["Buku", "Air"]))]
    assert classify(canonical_text(*_mcq("Apa arti 本?", ["Air", "Buku"])), existing) == "exact"
    assert classify(canonical_text(*_mcq("Apa arti 水?", ["Air", "Es"])), existing) == "new"


def test_plan_insert_only_new_items():
    existing = [_mcq("Apa arti 本?", ["Buku", "Air"])]
    new = [
        _mcq("Apa arti 本?", ["Air", "Buku"]),     # exact dup of existing → skip
        _mcq("Apa arti 水?", ["Air", "Es"]),       # new
        _mcq("Apa arti 火?", ["Api", "Es"]),       # new
    ]
    plan = plan_dedup(new, existing, mode="topup")
    assert plan.batch_action == "insert"          # only 1/3 duplicated → not a whole-batch dup
    assert plan.to_insert == [1, 2]
    assert plan.skipped == [0]


def test_plan_skip_all_when_batch_is_duplicate_topup():
    existing = [_mcq("q1", ["a", "b"]), _mcq("q2", ["c", "d"]), _mcq("q3", ["e", "f"])]
    new = list(existing)                           # identical batch (re-uploaded same file)
    plan = plan_dedup(new, existing, mode="topup")
    assert plan.batch_action == "skip_all"
    assert plan.to_insert == []
    assert plan.dup_fraction == 1.0


def test_plan_replace_all_when_batch_is_duplicate_rebuild():
    existing = [_mcq("q1", ["a", "b"]), _mcq("q2", ["c", "d"]), _mcq("q3", ["e", "f"])]
    new = list(existing)
    plan = plan_dedup(new, existing, mode="rebuild")
    assert plan.batch_action == "replace_all"      # archive old, insert fresh
    assert len(plan.to_insert) == 3


def test_plan_rebuild_replaces_with_totally_different_batch():
    # the regression fix: a fresh, DIFFERENT batch in rebuild must still replace_all (not append).
    existing = [_mcq("old q1", ["a", "b"]), _mcq("old q2", ["c", "d"])]
    new = [
        _mcq("brand new q1", ["x", "y"]),
        _mcq("brand new q2", ["m", "n"]),
        _mcq("brand new q3", ["p", "q"]),
    ]
    plan = plan_dedup(new, existing, mode="rebuild")
    assert plan.batch_action == "replace_all"
    assert plan.to_insert == [0, 1, 2]             # all distinct new items inserted
    assert plan.dup_fraction == 0.0                # none overlap existing → reported as info


def test_plan_rebuild_collapses_intra_batch_repeats():
    existing = [_mcq("old", ["a", "b"])]
    new = [_mcq("dup", ["a", "b"]), _mcq("dup", ["b", "a"]), _mcq("other", ["c", "d"])]
    plan = plan_dedup(new, existing, mode="rebuild")
    assert plan.batch_action == "replace_all"
    assert plan.to_insert == [0, 2]                # second copy of 'dup' collapsed


def test_plan_topup_partial_overlap_inserts_only_new():
    existing = [_mcq("q1", ["a", "b"]), _mcq("q2", ["c", "d"])]
    new = [_mcq("q1", ["b", "a"]), _mcq("new q", ["e", "f"])]   # one dup + one new
    plan = plan_dedup(new, existing, mode="topup")
    assert plan.batch_action == "insert"
    assert plan.to_insert == [1]
    assert plan.skipped == [0]


def test_plan_collapses_intra_batch_duplicates():
    new = [_mcq("same", ["a", "b"]), _mcq("same", ["b", "a"])]   # two copies of one item
    plan = plan_dedup(new, [], mode="topup")
    assert plan.to_insert == [0]                   # second copy collapsed


def test_plan_empty_batch():
    plan = plan_dedup([], [], mode="topup")
    assert plan.to_insert == [] and plan.batch_action == "insert"

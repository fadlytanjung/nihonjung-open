"""Exercise de-duplication (doc 39 §4, §6).

Why this exists: generation grounds on the *same ingested chapter* every time, and we may
accidentally re-upload the same file or re-run "Generate". Without guarding, the bank bloats with
near-identical items. So before inserting a freshly generated batch we:

1. **Fingerprint** each item with an order-independent canonical form (so re-ordered options /
   token lists hash the same).
2. Classify each new item against the chapter's existing items as **exact / near / new**
   (near = text similarity ≥ `near_threshold`, default 0.90).
3. Decide a **batch action** from the explicit `mode` (NOT from `dup_fraction`):
   - **rebuild** → **replace_all** unconditionally: the caller archives the existing active bank,
     so we insert ALL distinct new items (intra-batch repeats collapsed; existing-bank overlap is
     irrelevant because it is being archived).
   - **topup** → **insert** only the genuinely-new items; if the whole batch duplicates the
     existing bank (`dup_fraction ≥ batch_threshold`, default 0.90) → **skip_all**.
   `dup_fraction` is still reported in totals for information.

Pure + deterministic (stdlib only) so it is exhaustively unit-testable.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any

_WS = re.compile(r"\s+")

NEAR_THRESHOLD = 0.90      # an item ≥ this similar to an existing one counts as a duplicate
BATCH_THRESHOLD = 0.90     # a batch this duplicated overall is treated as a whole-chapter re-run


def _norm(s: str) -> str:
    return _WS.sub(" ", s.strip().lower())


def _string_leaves(value: Any, out: list[str]) -> None:
    """Collect every string leaf in a nested content dict/list (order-independent identity)."""
    if isinstance(value, str):
        t = _norm(value)
        if t:
            out.append(t)
    elif isinstance(value, dict):
        for v in value.values():
            _string_leaves(v, out)
    elif isinstance(value, (list, tuple)):
        for v in value:
            _string_leaves(v, out)
    elif isinstance(value, (int, float, bool)):
        out.append(_norm(str(value)))


def canonical_text(type_: str, content: dict[str, Any]) -> str:
    """An order-independent canonical string for an item: its type + its sorted text leaves.

    Sorting makes reordered MCQ options / sentence tokens canonicalize identically, so trivial
    shuffles don't evade dedup."""
    leaves: list[str] = []
    _string_leaves(content, leaves)
    return type_ + "|" + " ".join(sorted(leaves))


def fingerprint(type_: str, content: dict[str, Any]) -> str:
    """Stable exact-duplicate key (sha256 of the canonical form)."""
    return hashlib.sha256(canonical_text(type_, content).encode("utf-8")).hexdigest()


def similarity(a: str, b: str) -> float:
    """0..1 textual similarity (difflib ratio). 1.0 == identical canonical text."""
    if a == b:
        return 1.0
    return SequenceMatcher(None, a, b).ratio()


def classify(new_canon: str, existing_canons: list[str], *, near: float = NEAR_THRESHOLD) -> str:
    """'exact' | 'near' | 'new' for one item against the existing set."""
    best = 0.0
    for ec in existing_canons:
        r = similarity(new_canon, ec)
        if r >= 1.0:
            return "exact"
        best = max(best, r)
    return "near" if best >= near else "new"


@dataclass
class DedupDecision:
    index: int
    label: str          # 'exact' | 'near' | 'new'


@dataclass
class DedupPlan:
    to_insert: list[int] = field(default_factory=list)        # indices into the new batch to persist
    decisions: list[DedupDecision] = field(default_factory=list)
    batch_action: str = "insert"      # 'insert' | 'skip_all' | 'replace_all'
    dup_fraction: float = 0.0

    @property
    def skipped(self) -> list[int]:
        return [d.index for d in self.decisions if d.index not in self.to_insert]


def plan_dedup(
    new_items: list[tuple[str, dict[str, Any]]],     # (type, content) per new item
    existing_items: list[tuple[str, dict[str, Any]]],
    *,
    mode: str = "topup",                              # 'topup' (skip dups) | 'rebuild' (replace)
    near: float = NEAR_THRESHOLD,
    batch: float = BATCH_THRESHOLD,
) -> DedupPlan:
    """Decide what to insert vs skip — semantics are explicit per mode, NOT gated by dup_fraction.

    - **rebuild**: ALWAYS `replace_all`. The existing active bank is archived by the caller, so we
      insert ALL distinct new items — only intra-batch repeats are collapsed; we do NOT skip an
      item merely because it resembles the soon-to-be-archived existing bank.
    - **topup**: insert only items that are genuinely new vs the existing bank (exact/near dups are
      skipped). If the whole batch duplicates the existing bank (`dup_fraction ≥ batch`) → skip_all.

    `dup_fraction` (= exact+near vs existing / len(new)) is always reported for info.
    Intra-batch duplicates are collapsed in both modes (the same item is never inserted twice).
    """
    if not new_items:
        return DedupPlan(to_insert=[], decisions=[], batch_action="insert", dup_fraction=0.0)

    existing_canons = [canonical_text(t, c) for t, c in existing_items]
    canons = [canonical_text(t, c) for t, c in new_items]

    # classify each item vs the existing bank + report the duplicate fraction (info only)
    decisions: list[DedupDecision] = []
    dup_vs_existing = 0
    for i, canon in enumerate(canons):
        label = classify(canon, existing_canons, near=near)
        if label in ("exact", "near"):
            dup_vs_existing += 1
        decisions.append(DedupDecision(index=i, label=label))
    dup_fraction = dup_vs_existing / len(new_items)

    # intra-batch de-dup: keep the first occurrence of each item, drop later repeats
    seen_in_batch: list[str] = []
    distinct: list[int] = []
    for i, canon in enumerate(canons):
        if any(similarity(canon, sb) >= near for sb in seen_in_batch):
            continue
        seen_in_batch.append(canon)
        distinct.append(i)

    if mode == "rebuild":
        # archive-and-replace: insert every DISTINCT new item, regardless of overlap with existing
        return DedupPlan(to_insert=distinct, decisions=decisions,
                         batch_action="replace_all", dup_fraction=dup_fraction)

    # topup: skip the whole insert when the batch just reproduces the existing bank
    if dup_fraction >= batch:
        return DedupPlan(to_insert=[], decisions=decisions,
                         batch_action="skip_all", dup_fraction=dup_fraction)

    # otherwise insert only the genuinely-new items (and never an intra-batch repeat)
    new_indices = [i for i in distinct if decisions[i].label == "new"]
    return DedupPlan(to_insert=new_indices, decisions=decisions,
                     batch_action="insert", dup_fraction=dup_fraction)

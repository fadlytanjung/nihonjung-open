"""Section timing for an exam session (spec 005, AC-005-5). Pure — the clock is passed in.

A simulation runs its three sections one after another. Section 1 opens at start; each later
section opens when the learner starts it (after a break, as in the real test), with its own
deadline (now + its minutes). A section closes by hand or when its deadline plus `GRACE` (network
and clock slack) has passed; answers are accepted only while it is open. Practice has no clock.
Sections are stored as JSON dicts with ISO timestamps; every function returns new dicts.
"""
from datetime import datetime, timedelta
from typing import Any

from app.services.exam_layout import MONDAI_BY_ID, SECTION_BY_ID, SECTIONS

GRACE = timedelta(seconds=30)
REVIEW_SCOPE = "review"

Sections = list[dict[str, Any]]


def _iso(t: datetime) -> str:
    return t.isoformat()


def _at(s: str | None) -> datetime | None:
    return datetime.fromisoformat(s) if s else None


def practice_title(scope: str) -> str:
    if scope == REVIEW_SCOPE:
        return "Ulangi yang salah"
    if scope in SECTION_BY_ID:
        return SECTION_BY_ID[scope].title  # type: ignore[index]
    m = MONDAI_BY_ID[scope]
    return f"{SECTION_BY_ID[m.section].title} · {m.title} {m.kind}"


def new_sections(mode: str, scope: str | None, now: datetime) -> Sections:
    if mode == "practice":
        return [{"n": 1, "id": scope, "title": practice_title(scope or ""), "minutes": None,
                 "state": "open", "deadline": None, "closed_at": None}]
    return [
        {"n": s.n, "id": s.id, "title": s.title, "minutes": s.minutes,
         "state": "open" if s.n == 1 else "pending",
         "deadline": _iso(now + timedelta(minutes=s.minutes)) if s.n == 1 else None, "closed_at": None}
        for s in SECTIONS
    ]


def advance(sections: Sections, now: datetime) -> Sections:
    """Close the open section if its deadline + grace has passed; it closes at its deadline."""
    secs = [dict(s) for s in sections]
    for s in secs:
        deadline = _at(s["deadline"])
        if s["state"] == "open" and deadline is not None and now > deadline + GRACE:
            s["state"], s["closed_at"] = "closed", s["deadline"]
    return secs


def close(sections: Sections, n: int, now: datetime) -> Sections | None:
    """Close section `n` by hand. Idempotent on a closed section; None when the section is still
    pending or does not exist."""
    secs = [dict(s) for s in sections]
    target = next((s for s in secs if s["n"] == n), None)
    if target is None or target["state"] == "pending":
        return None
    if target["state"] == "open":
        target["state"], target["closed_at"] = "closed", _iso(now)
    return secs


def open_section(sections: Sections, n: int, now: datetime) -> Sections | None:
    """Start section `n`: it must be pending and every earlier section closed. Idempotent on an
    open section; None otherwise (no skipping ahead, no reopening)."""
    secs = [dict(s) for s in sections]
    target = next((s for s in secs if s["n"] == n), None)
    if target is None or target["state"] == "closed":
        return None
    if target["state"] == "open":
        return secs
    if any(s["state"] != "closed" for s in secs if s["n"] < n):
        return None
    target["state"] = "open"
    target["deadline"] = _iso(now + timedelta(minutes=target["minutes"])) if target["minutes"] else None
    return secs


def close_all(sections: Sections, now: datetime) -> Sections:
    return [{**s, "state": "closed", "closed_at": s["closed_at"] or _iso(now)} for s in sections]


def accepts(sections: Sections, section_n: int, now: datetime, *, mode: str) -> bool:
    if mode == "practice":
        return True
    s = next((x for x in sections if x["n"] == section_n), None)
    if s is None or s["state"] != "open":
        return False
    deadline = _at(s["deadline"])
    return deadline is None or now <= deadline + GRACE


def all_closed(sections: Sections) -> bool:
    return all(s["state"] == "closed" for s in sections)

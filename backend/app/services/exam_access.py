"""Who may open exam practice (spec 005). Pure rule — no I/O.

Exam practice shows a JLPT level, which the rest of the app never does (constitution P12), so it
is visible only to users an admin enables. Admins always have it.
"""


def has_exam_access(*, role: str, flag: bool | None) -> bool:
    """`flag` is the user's `quotas.exam_access`; None when unknown (no row or no column)."""
    return role == "admin" or flag is True

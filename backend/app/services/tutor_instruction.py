"""What the live tutor is told (spec 004c, design §8): the opening instruction, the cues that
make it speak, the notes it takes in silently, and how much of a line the learner really heard.

Pure functions — the teaching policy is assembled and steered by code, and tested without a model.
"""
from __future__ import annotations

import re

from app.prompts import render
from app.schemas.tutor import Level
from app.services.tutor_graph import constraints_for

SYSTEM = "[Lesson system]"
_LANG = {"en": "English", "id": "Indonesian"}
_CORRECTION_EXAMPLE = {
    "en": 'Example: "「コーヒーが すきです」. We use が with すき, not を. Try saying it!"',
    "id": 'Contoh: "「コーヒーが すきです」. Dengan すき kita pakai が, bukan を. Coba ucapkan lagi, ya!"',
}
_HELP_EXAMPLE = {
    "en": 'Example: "Sure! You can say 「えいがを みるのが すきです」. Give it a try!"',
    "id": 'Contoh: "Bisa! Kamu bisa bilang 「えいがを みるのが すきです」. Ayo coba ucapkan!"',
}
# The provider's end-of-speech silence window by level (ms). S2: a longer window is more patient
# and exactly that much slower; these are the starting values of design §6.1.
# Shortened on 2026-11-16 after the owner's first session felt slow ("not smooth"): the reply
# arrives about this long + 0.4 s after speech ends.
SILENCE_MS: dict[str, int] = {"beginner": 1000, "developing": 900, "confident": 800}


def lang_name(ui_lang: str) -> str:
    return _LANG.get(ui_lang, "English")


def build_instruction(
    *, ui_lang: str, level: Level, goals: list[str], weak: list[str], vocab: list[str]
) -> str:
    lang = ui_lang if ui_lang in _LANG else "en"
    return render(
        "tutor_live",
        ui_lang_name=_LANG[lang],
        constraints=constraints_for(level),
        correction_example=_CORRECTION_EXAMPLE[lang],
        help_example=_HELP_EXAMPLE[lang],
        goals=" → ".join(goals) if goals else "free conversation — follow the learner",
        weak=", ".join(weak) if weak else "nothing recorded yet",
        vocab="、".join(vocab[:40]) if vocab else "(none)",
    )


_JA = r"ぁ-ゖァ-ヺー一-鿿、。！？「」"
_JA_GAP = re.compile(rf"(?<=[{_JA}])[ \u3000]+(?=[{_JA}])")
_PUNCT_GAP = re.compile(r"(?<=[、。！？]) +| +(?=[、。！？])")
_HAS_JA = re.compile(r"[ぁ-ゖァ-ヺ一-鿿]")


def clean_transcript(text: str) -> str:
    """Tidy a line of transcription for display and analysis: the transcriber puts a space
    between Japanese words (`私 は 学生 です 。`), which Japanese does not have."""
    out = _JA_GAP.sub("", " ".join((text or "").split()))
    return _PUNCT_GAP.sub("", out)  # and never a space next to Japanese punctuation


def usable_corrections(corrections: list[dict], learner_text: str) -> list[dict]:
    """Corrections worth showing. The side analysis works from an imperfect transcript, and on
    2026-11-16 it "corrected" the learner's name and a mis-heard greeting. A correction is kept
    only when it is about Japanese the learner actually said: the original must contain Japanese,
    appear in their line, and differ from the fix."""
    said = clean_transcript(learner_text).replace(" ", "")
    out = []
    for c in corrections or []:
        original = clean_transcript(str(c.get("original") or "")).replace(" ", "")
        fixed = str(c.get("fixed") or "").strip()
        if not original or not fixed or not _HAS_JA.search(original):
            continue
        if original not in said or original == fixed.replace(" ", ""):
            continue
        out.append(c)
    return out[:2]


def silence_ms(level: str) -> int:
    return SILENCE_MS.get(level, SILENCE_MS["beginner"])


# ── cues: sent as realtime text, the model answers them aloud ────────────────────────────────
def greeting_cue(greeting_word: str) -> str:
    return (
        f"{SYSTEM} The call has just started. Greet the learner with 「{greeting_word}」 and ask "
        "one very easy question. One short sentence each."
    )


def checkin_cue(ui_lang: str) -> str:
    return (
        f"{SYSTEM} The learner has been quiet for a while. Warmly check in once, in "
        f"{lang_name(ui_lang)}: ask if they are still there, or offer ONE easy Japanese phrase "
        "they could say next. One or two short sentences. Do not repeat your last question word for word."
    )


def hint_cue(ui_lang: str) -> str:
    return (
        f"{SYSTEM} The learner tapped 'I don't know what to say'. In {lang_name(ui_lang)}, give "
        "them ONE short Japanese sentence they can say right now for the current topic, and "
        "invite them to try it. Do not re-ask anything they already answered."
    )


def wrapup_cue(ui_lang: str) -> str:
    return (
        f"{SYSTEM} The session ends in a few seconds. Say one short, warm goodbye — a few words of "
        f"praise in {lang_name(ui_lang)} and 「またね」. Ask no question."
    )


# ── notes: appended silently ─────────────────────────────────────────────────────────────────
def cut_off_note(heard: str) -> str:
    if heard.strip():
        return (
            f"{SYSTEM} You were interrupted. The learner only heard this much of your last line: "
            f"«{heard.strip()}». They did not hear the rest — do not assume they did."
        )
    return f"{SYSTEM} You were interrupted before the learner heard any of your last line."


def truncate_heard(text: str, played_ms: float, total_ms: float) -> str:
    """The part of a spoken line the learner heard, given how much of its audio was played.

    The model sends audio about ten times faster than real time (S2), so "sent" says nothing
    about "heard"; the browser's player is the only clock. Proportional by characters, cut back
    to the last sentence or clause boundary so the transcript does not end mid-word."""
    if total_ms <= 0 or played_ms <= 0:
        return ""
    if played_ms >= total_ms:
        return text
    cut = int(len(text) * played_ms / total_ms)
    head = text[:cut]
    for i in range(len(head) - 1, -1, -1):
        if head[i] in "。！？!?、,. ":
            return head[: i + 1].strip()
    return head.strip()

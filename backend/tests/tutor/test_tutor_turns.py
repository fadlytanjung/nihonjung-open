"""The live engine's turn-taking — spec 004c, owner feedback 2026-11-17 ("when I stop to think,
the AI carries on"). Pure: frame levels and times in, actions out."""
from array import array

import pytest

from app.services.tutor_turns import FRAME_S, TurnTaker, frame_db

ROOM, VOICE = -60.0, -25.0


def run(tt: TurnTaker, plan: list[tuple[float, float]], *, t0: float = 0.0, tutor_audible=False):
    """plan: (seconds, dB) segments. Returns [(time, action)]."""
    out, t = [], t0
    for secs, db in plan:
        for _ in range(round(secs / FRAME_S)):
            t += FRAME_S
            out += [(round(t, 2), a) for a in tt.frame(db, t, tutor_audible=tutor_audible)]
    return out, t


def actions(events):
    return [a for _, a in events]


def test_frame_db():
    assert frame_db(b"") == -120.0
    assert frame_db(array("h", [0] * 640).tobytes()) == -120.0
    assert frame_db(array("h", [3277] * 640).tobytes()) == pytest.approx(-20, abs=0.1)


def test_a_full_sentence_closes_after_the_level_wait():
    tt = TurnTaker("beginner")
    ev, _ = run(tt, [(1.0, ROOM), (2.0, VOICE), (2.0, ROOM)])
    assert actions(ev) == ["open", "pause", "close"]
    opened, closed = ev[0][0], ev[-1][0]
    assert closed - (opened + 2.0 - 3 * FRAME_S) == pytest.approx(1.6, abs=0.05)


def test_owner_case_a_short_word_then_thinking_does_not_end_the_turn():
    """「はい……」 then two seconds of thinking, then the rest: ONE turn."""
    tt = TurnTaker("beginner")
    ev, _ = run(tt, [(1.0, ROOM), (0.5, VOICE), (2.2, ROOM), (1.5, VOICE), (2.0, ROOM)])
    assert actions(ev) == ["open", "pause", "resume", "pause", "close"]


def test_a_short_answer_alone_still_ends_after_the_thinking_wait():
    tt = TurnTaker("beginner")
    ev, _ = run(tt, [(1.0, ROOM), (0.5, VOICE), (3.0, ROOM)])
    assert actions(ev)[-1] == "close"
    assert ev[-1][0] - 1.5 == pytest.approx(2.6, abs=0.05)


def test_higher_levels_wait_less():
    waits = {}
    for level in ("beginner", "developing", "confident"):
        tt = TurnTaker(level)
        ev, _ = run(tt, [(1.0, ROOM), (2.0, VOICE), (2.5, ROOM)])
        waits[level] = ev[-1][0] - 3.0
    assert waits["beginner"] > waits["developing"] > waits["confident"]


def test_a_cough_does_not_open_a_turn():
    tt = TurnTaker()
    ev, _ = run(tt, [(1.0, ROOM), (0.08, VOICE), (1.0, ROOM)])
    assert ev == []


def test_a_listening_sound_over_the_tutor_does_not_interrupt_but_real_speech_does():
    tt = TurnTaker()
    ev, t = run(tt, [(1.0, ROOM), (0.3, VOICE), (0.5, ROOM)], tutor_audible=True)  # 「はい」
    assert ev == []
    ev, _ = run(tt, [(0.6, VOICE)], t0=t, tutor_audible=True)
    assert actions(ev) == ["open"]


def test_echo_residue_and_steady_noise_never_open_a_turn():
    tt = TurnTaker()
    ev, _ = run(tt, [(10.0, -56.0)], tutor_audible=True)  # spike S1 residue level
    assert ev == []


def test_tick_closes_when_frames_stop_and_close_now_for_mute():
    tt = TurnTaker()
    _, t = run(tt, [(1.0, ROOM), (2.0, VOICE)])
    assert tt.tick(t + 0.5) == ["pause"]
    assert tt.tick(t + 1.7) == ["close"]
    _, t = run(tt, [(2.0, VOICE)], t0=t + 2)
    assert tt.close_now() is True and tt.open is False
    assert tt.close_now() is False

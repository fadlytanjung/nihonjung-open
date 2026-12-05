"""When the learner's turn starts and ends — the live engine's own turn-taking (spec 004c).

The model's built-in detector ends a turn after a fixed silence, so a learner who stops to think
("はい…… えーと……") lost the turn and the tutor carried on (owner, 2026-11-17). With the model in
manual mode, the relay decides instead, from the microphone level of each 40 ms frame:

* **Start** after 120 ms of voice — or 400 ms while the tutor is audible, so a short listening
  sound (はい, うん) does not cut the tutor off.
* **End** after a silence that depends on what came before it: a full sentence from a beginner
  gets 1.6 s; something short (under 1.2 s of voice — はい, えーと, あの) is usually the start of
  a thought and gets 2.6 s. Higher levels get less.

Pure: frames and times in, actions out. Tested in `tests/tutor/test_tutor_turns.py`.
The client runs the same kind of gate to lower the tutor's voice early (`speechGate.ts`).
"""
from __future__ import annotations

import math
from array import array

FRAME_S = 0.04
WAIT_S = {"beginner": 1.6, "developing": 1.3, "confident": 1.0}
SHORT_SPEECH_S = 1.2   # less voice than this before a silence → probably still thinking
THINKING_WAIT_S = 2.6  # how long a "still thinking" silence is allowed
PAUSING_AFTER_S = 0.4  # silence after which the UI may say "take your time"


def frame_db(pcm16: bytes) -> float:
    """Level of one little-endian PCM16 frame in dBFS (-120 for digital silence)."""
    samples = array("h")
    samples.frombytes(pcm16[: len(pcm16) // 2 * 2])
    if not samples:
        return -120.0
    rms = math.sqrt(sum(v * v for v in samples) / len(samples)) / 32768
    return 20 * math.log10(rms) if rms > 0 else -120.0


class TurnTaker:
    def __init__(
        self,
        level: str = "beginner",
        *,
        margin_db: float = 12.0,
        min_speech_db: float = -45.0,
        floor_min_db: float = -70.0,
        start_frames: int = 3,
        start_frames_over_tutor: int = 10,
    ) -> None:
        self.level = level
        self._margin, self._min_speech, self._floor_min = margin_db, min_speech_db, floor_min_db
        self._start, self._start_over_tutor = start_frames, start_frames_over_tutor
        self.floor_db = -60.0
        self.open = False
        self.paused = False
        self.speech_s = 0.0
        self._loud_run = 0
        self._last_loud = 0.0

    def wait_s(self) -> float:
        base = WAIT_S.get(self.level, WAIT_S["beginner"])
        return max(base, THINKING_WAIT_S) if self.speech_s < SHORT_SPEECH_S else base

    def frame(self, db: float, now: float, *, tutor_audible: bool) -> list[str]:
        """Feed one frame. Returns any of "open", "pause", "resume", "close"."""
        loud = db > max(self.floor_db + self._margin, self._min_speech)
        if loud:
            self._loud_run += 1
        else:
            self._loud_run = 0
            # Track the room only while it is quiet: follow it down fast, up slowly.
            step = 0.2 if db < self.floor_db else 0.02
            self.floor_db = max(self._floor_min, self.floor_db + (db - self.floor_db) * step)

        if not self.open:
            if self._loud_run >= (self._start_over_tutor if tutor_audible else self._start):
                self.open, self.paused = True, False
                self.speech_s = self._loud_run * FRAME_S
                self._last_loud = now
                return ["open"]
            return []
        if loud:
            self.speech_s += FRAME_S
            self._last_loud = now
            if self.paused:
                self.paused = False
                return ["resume"]
            return []
        return self.tick(now)

    def tick(self, now: float) -> list[str]:
        """Time passing without frames (or between them): may end the turn."""
        if not self.open:
            return []
        silent = now - self._last_loud
        if silent >= self.wait_s():
            self.open, self.paused, self._loud_run = False, False, 0
            return ["close"]
        if not self.paused and silent >= PAUSING_AFTER_S:
            self.paused = True
            return ["pause"]
        return []

    def close_now(self) -> bool:
        """End the turn at once (the learner muted). True if one was open."""
        was = self.open
        self.open, self.paused, self._loud_run = False, False, 0
        return was

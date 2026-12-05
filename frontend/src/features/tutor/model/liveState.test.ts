import { describe, expect, it } from "vitest";

import { initialLiveState, liveReducer, type LiveAction, type LiveState } from "./liveState";

const run = (actions: LiveAction[], from: LiveState = initialLiveState) => actions.reduce(liveReducer, from);

const OPEN: LiveAction[] = [
  { type: "local/connecting" },
  { type: "session_started", session_id: "s", engine: "live", level: "beginner", session_secs: 240 },
];

describe("liveReducer", () => {
  it("AC-004c-10: the countdown length comes from the server", () => {
    const s = run(OPEN);
    expect(s.status).toBe("live");
    expect(s.sessionSecs).toBe(240);
  });

  it("AC-004c-5: an exchange shows the learner's words, then the tutor's caption streaming, then both as turns", () => {
    let s = run([...OPEN, { type: "stt_partial", text: "こんに" }, { type: "stt_partial", text: "こんにちは" }]);
    expect(s.partial).toBe("こんにちは");
    s = run(
      [
        { type: "learner_final", turn_id: "l1", text: "こんにちは" },
        { type: "audio_start", turn_id: "t1" },
        { type: "tutor_caption", turn_id: "t1", delta: "はい。", is_final: false },
        { type: "tutor_caption", turn_id: "t1", delta: "げんきですか。", is_final: false },
      ],
      s,
    );
    expect(s.partial).toBe("");
    expect(s.live).toEqual({ turnId: "t1", text: "はい。げんきですか。" });
    expect(s.turn).toBe("speaking");
    s = run([{ type: "tutor_caption", turn_id: "t1", delta: "", text: "はい。げんきですか。", is_final: true }], s);
    expect(s.live).toBeNull();
    expect(s.turns.map((t) => [t.role, t.text])).toEqual([
      ["learner", "こんにちは"],
      ["tutor", "はい。げんきですか。"],
    ]);
  });

  it("AC-004c-7: helpers arrive later and are attached to the right lines", () => {
    const s = run([
      ...OPEN,
      { type: "learner_final", turn_id: "l1", text: "こんにちは" },
      { type: "tutor_caption", turn_id: "t1", delta: "", text: "はい。", is_final: true },
      { type: "tutor_meta", turn_id: "t1", reply_romaji: "hai", reply_en: "Yes." },
      { type: "learner_meta", turn_id: "l1", romaji: "konnichiwa", en: "Hello" },
      { type: "correction", original: "a", fixed: "b", note: "n", tag: "particle" },
    ]);
    expect(s.turns[1]).toMatchObject({ romaji: "hai", replyEn: "Yes." });
    expect(s.turns[0]).toMatchObject({ romaji: "konnichiwa", replyEn: "Hello" });
    expect(s.correction?.value.fixed).toBe("b");
  });

  it("a new learner line retires the previous chips", () => {
    const s = run([
      ...OPEN,
      { type: "correction", original: "a", fixed: "b", note: "n", tag: "t" },
      { type: "scaffold", want: "w", say_ja: "s", romaji: "r" },
      { type: "learner_final", turn_id: "l2", text: "つぎ" },
    ]);
    expect(s.correction).toBeNull();
    expect(s.scaffold).toBeNull();
    expect(s.turn).toBe("thinking");
  });

  it("a pause mid-turn is shown as the tutor waiting, not as its turn", () => {
    const s = run([...OPEN, { type: "turn_state", state: "learner_speaking" }, { type: "turn_state", state: "pausing" }]);
    expect(s.turn).toBe("pausing");
    expect(run([{ type: "turn_state", state: "thinking" }], s).turn).toBe("thinking");
  });

  it("AC-004c-6: an interruption hands the turn to the learner", () => {
    const s = run([...OPEN, { type: "audio_start", turn_id: "t1" }, { type: "interrupted" }]);
    expect(s.turn).toBe("learner_speaking");
  });

  it("AC-004c-9/10/12: the recap wins over the end reason; idle and time end normally", () => {
    const recap: LiveAction = {
      type: "recap", session_id: "s", wins: ["w"], improve: [], tip: "t", corrections: [], minutes: 3,
      duration_secs: 180, level_end: "beginner",
    };
    for (const reason of ["idle", "time", "user", "quota"]) {
      const s = run([...OPEN, recap, { type: "session_end", reason }]);
      expect(s.status).toBe("recap");
      expect(s.endReason).toBe(reason);
    }
    expect(run([...OPEN, { type: "session_end", reason: "quota" }]).status).toBe("blocked");
  });

  it("ending mid-sentence clears the caption that was still streaming", () => {
    const s = run([
      ...OPEN,
      { type: "audio_start", turn_id: "t9" },
      { type: "tutor_caption", turn_id: "t9", delta: "はい。", is_final: false },
      { type: "stt_partial", text: "あの" },
      { type: "recap", session_id: "s", wins: [], improve: [], tip: "", corrections: [], minutes: 1, duration_secs: 60, level_end: "beginner" },
    ]);
    expect(s.live).toBeNull();
    expect(s.partial).toBe("");
  });

  it("AC-004c-11: a cap mid-session is flagged for the end modal", () => {
    const s = run([...OPEN, { type: "quota", remaining_audio_seconds: 42 }, { type: "quota_exceeded", kind: "audio" }]);
    expect(s.remaining).toBe(42);
    expect(s.quotaExceeded).toBe("audio");
  });

  it("AC-004c-13: live_unavailable is an error the page can offer the classic tutor for", () => {
    const s = run([{ type: "local/connecting" }, { type: "error", code: "live_unavailable" }]);
    expect(s.status).toBe("error");
    expect(s.error).toBe("live_unavailable");
  });

  it("a socket close mid-session is an error; after the recap it is not", () => {
    expect(run([...OPEN, { type: "local/closed" }]).status).toBe("error");
    const done = run([
      ...OPEN,
      { type: "recap", session_id: "s", wins: [], improve: [], tip: "", corrections: [], minutes: 1, duration_secs: 60, level_end: "beginner" },
      { type: "local/closed" },
    ]);
    expect(done.status).toBe("recap");
  });
});

/**
 * The live tutor session as a pure reducer (spec 004c): server frames in, screen state out.
 * No audio and no sockets here, so every transition is unit-tested (`liveState.test.ts`).
 */
import type { TurnState, TutorLiveMsg } from "@/shared/api/tutorLiveWs";

import type { Correction, Recap, Scaffold, TutorTurn } from "./types";

export type LiveStatus = "idle" | "connecting" | "live" | "recap" | "blocked" | "error";

export interface LiveState {
  status: LiveStatus;
  /** What is happening right now — drives the orb and its label. */
  turn: TurnState;
  turns: TutorTurn[];
  /** The tutor line being spoken, as its caption streams in. */
  live: { turnId: string; text: string } | null;
  /** The learner's words as they speak. */
  partial: string;
  scaffold: Scaffold | null;
  correction: { value: Correction; n: number } | null;
  recap: Recap | null;
  sessionSecs: number;
  /** Seconds of today's allowance left, when the server reports it. */
  remaining: number | null;
  quotaExceeded: "audio" | "tokens" | null;
  error: string | null;
  endReason: string | null;
}

export const initialLiveState: LiveState = {
  status: "idle",
  turn: "listening",
  turns: [],
  live: null,
  partial: "",
  scaffold: null,
  correction: null,
  recap: null,
  sessionSecs: 180,
  remaining: null,
  quotaExceeded: null,
  error: null,
  endReason: null,
};

export type LiveAction =
  | TutorLiveMsg
  | { type: "local/connecting" }
  | { type: "local/error"; code: string }
  | { type: "local/closed" }
  | { type: "local/reset" };

const patchTurn = (turns: TutorTurn[], id: string, patch: Partial<TutorTurn>): TutorTurn[] =>
  turns.map((t) => (t.id === id ? { ...t, ...patch } : t));

export function liveReducer(s: LiveState, a: LiveAction): LiveState {
  switch (a.type) {
    case "local/connecting":
      return { ...initialLiveState, status: "connecting" };
    case "local/reset":
      return initialLiveState;
    case "local/error":
      return { ...s, status: "error", error: a.code };
    case "local/closed":
      // A close after a recap or a server-side end is normal; anything else mid-session is an error.
      return s.status === "live" || s.status === "connecting" ? { ...s, status: "error", error: "closed" } : s;
    case "session_started":
      return { ...s, status: "live", sessionSecs: a.session_secs ?? s.sessionSecs, turn: "speaking" };
    case "turn_state":
      return { ...s, turn: a.state };
    case "stt_partial":
      return { ...s, partial: a.text };
    case "learner_final":
      return {
        ...s,
        partial: "",
        turn: "thinking",
        // A new learner line retires the previous exchange's chips.
        correction: null,
        scaffold: null,
        turns: [...s.turns, { id: a.turn_id, role: "learner", text: a.text }],
      };
    case "learner_meta":
      return { ...s, turns: patchTurn(s.turns, a.turn_id, { romaji: a.romaji ?? null, replyEn: a.en ?? null }) };
    case "audio_start":
      return { ...s, turn: "speaking", live: { turnId: a.turn_id, text: "" } };
    case "tutor_caption": {
      if (!a.is_final) {
        const text = (s.live?.turnId === a.turn_id ? s.live.text : "") + a.delta;
        return { ...s, live: { turnId: a.turn_id, text } };
      }
      const text = (a.text ?? s.live?.text ?? "").trim();
      return {
        ...s,
        live: null,
        turns: text ? [...s.turns, { id: a.turn_id, role: "tutor", text }] : s.turns,
      };
    }
    case "tutor_meta":
      return {
        ...s,
        turns: patchTurn(s.turns, a.turn_id, { romaji: a.reply_romaji ?? null, replyEn: a.reply_en ?? null }),
      };
    case "interrupted":
      return { ...s, turn: "learner_speaking" };
    case "correction":
      return {
        ...s,
        correction: {
          value: { original: a.original, fixed: a.fixed, note: a.note, tag: a.tag },
          n: (s.correction?.n ?? 0) + 1,
        },
      };
    case "scaffold":
      return { ...s, scaffold: { want: a.want, sayJa: a.say_ja, romaji: a.romaji } };
    case "quota":
      return { ...s, remaining: a.remaining_audio_seconds };
    case "quota_exceeded":
      return { ...s, quotaExceeded: a.kind };
    case "recap":
      return {
        ...s,
        status: "recap",
        // The session is over: drop a caption that was still streaming and the learner's partial.
        live: null,
        partial: "",
        turn: "listening",
        recap: { wins: a.wins, improve: a.improve ?? [], tip: a.tip ?? "", corrections: a.corrections, minutes: a.minutes },
      };
    case "session_end":
      return {
        ...s,
        endReason: a.reason,
        status: s.recap ? "recap" : a.reason === "quota" ? "blocked" : "idle",
      };
    case "error":
      return {
        ...s,
        status: a.code === "quota_exceeded" ? "blocked" : "error",
        error: a.code,
      };
    default:
      return s;
  }
}

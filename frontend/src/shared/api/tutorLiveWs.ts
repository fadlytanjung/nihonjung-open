/**
 * Live tutor engine over our WebSocket relay (`WS /tutor/session`, spec 004c). Same endpoint as
 * the classic engine — the server decides which engine a session gets and says so in
 * `session_started.engine`. Up: binary 16 kHz PCM16 mic frames + small JSON controls.
 * Down: JSON events + binary 24 kHz PCM16 tutor audio. No provider key in the browser (ADR-004).
 */
import { useAuthStore } from "@/store/authStore";

import type { CorrectionMsg, Level, RecapMsg, ScaffoldMsg } from "./tutorWs";

const BASE = import.meta.env.VITE_API_BASE_URL as string;
const WS_BASE = BASE.replace(/^http/, "ws");

/** `pausing`: the learner stopped mid-turn and the tutor is waiting for them (not answering yet). */
export type TurnState = "listening" | "learner_speaking" | "pausing" | "thinking" | "speaking" | "check_in";

export type TutorLiveMsg =
  | { type: "session_started"; session_id: string; engine?: "live" | "classic"; level: Level; session_secs?: number }
  | { type: "turn_state"; state: TurnState }
  | { type: "stt_partial"; text: string }
  | { type: "learner_final"; turn_id: string; text: string }
  | { type: "learner_meta"; turn_id: string; romaji?: string | null; en?: string | null }
  | { type: "tutor_caption"; turn_id: string; delta: string; is_final: boolean; text?: string }
  | { type: "tutor_meta"; turn_id: string; reply_romaji?: string | null; reply_en?: string | null }
  | { type: "audio_start"; turn_id: string }
  | { type: "audio_end"; turn_id: string }
  | { type: "interrupted" }
  | ScaffoldMsg
  | CorrectionMsg
  | { type: "quota"; remaining_audio_seconds: number }
  | { type: "quota_exceeded"; kind: "audio" | "tokens" }
  | RecapMsg
  | { type: "session_end"; reason: string }
  | { type: "error"; code: string; message?: string };

export interface TutorLiveHandle {
  sendAudio(pcm16: ArrayBuffer): void;
  playback(turnId: string, playedMs: number, ended: boolean): void;
  mute(on: boolean): void;
  hint(): void;
  end(): void;
  close(): void;
}

export function openTutorLiveWs(
  opts: { scenarioId: string | null; lesson?: number | null; uiLang: "id" | "en"; selfReport?: Level | null },
  handlers: { onMessage: (m: TutorLiveMsg) => void; onAudio: (pcm16: ArrayBuffer) => void; onClose: () => void },
): TutorLiveHandle {
  const token = useAuthStore.getState().accessToken;
  const ws = new WebSocket(`${WS_BASE}/tutor/session`);
  ws.binaryType = "arraybuffer";
  const json = (m: object) => {
    if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(m));
  };

  ws.onopen = () => {
    if (!token) {
      handlers.onMessage({ type: "error", code: "unauthenticated" });
      ws.close();
      return;
    }
    json({
      type: "start",
      access_token: token,
      scenario_id: opts.scenarioId ?? null,
      lesson: opts.lesson ?? null,
      ui_lang: opts.uiLang,
      self_report: opts.selfReport ?? null,
    });
  };
  ws.onmessage = (e) => {
    if (typeof e.data === "string") {
      try {
        handlers.onMessage(JSON.parse(e.data) as TutorLiveMsg);
      } catch {
        /* ignore a malformed frame */
      }
    } else {
      handlers.onAudio(e.data as ArrayBuffer);
    }
  };
  ws.onclose = () => handlers.onClose();

  return {
    sendAudio(pcm16) {
      if (ws.readyState === WebSocket.OPEN) ws.send(pcm16);
    },
    playback: (turnId, playedMs, ended) =>
      json({ type: "playback", turn_id: turnId, played_ms: Math.round(playedMs), ended }),
    mute: (on) => json({ type: "mute", on }),
    hint: () => json({ type: "hint" }),
    end: () => json({ type: "end" }),
    close: () => ws.close(),
  };
}

/**
 * AI Tutor over our WebSocket proxy (`WS /tutor/session`, backend docs 47/48).
 *
 * Full-duplex: stream continuous mic PCM (base64 `audio` frames) and receive caption frames (JSON)
 * + spoken reply (binary MP3 clauses), with barge-in. No provider keys touch the browser (ADR-004);
 * auth rides in the `start` frame. `scenarioId` is optional — null/"free_talk" opens free talk.
 */
import { tlog } from "@/features/tutor/lib/tutorLog";
import { useAuthStore } from "@/store/authStore";

const BASE = import.meta.env.VITE_API_BASE_URL as string;
const WS_BASE = BASE.replace(/^http/, "ws");

/** Short, base64-free summary of a server frame for the debug log. */
function summarize(m: TutorServerMsg): string {
  switch (m.type) {
    case "session_started": return `level=${m.level} secs=${m.session_secs ?? "?"}`;
    case "stt_partial": return JSON.stringify(m.text.slice(0, 48));
    case "learner_final": return JSON.stringify(m.text.slice(0, 48));
    case "learner_meta": return m.en ? JSON.stringify(m.en.slice(0, 40)) : "(no en)";
    case "tutor_caption": return m.is_final ? `FINAL ${JSON.stringify((m.text ?? "").slice(0, 48))}` : `+${JSON.stringify(m.delta)}`;
    case "correction": return `${m.original?.slice(0, 16)} → ${m.fixed?.slice(0, 16)}`;
    case "scaffold": return JSON.stringify(m.say_ja);
    case "pace": return m.direction;
    case "quota": return `${m.remaining_audio_seconds}s left`;
    case "quota_exceeded": return `kind=${m.kind}`;
    case "session_end": return `reason=${m.reason}`;
    case "error": return `${m.code}${m.message ? ` (${m.message})` : ""}`;
    default: return "";
  }
}

export type Level = "beginner" | "developing" | "confident";

export interface ScaffoldMsg {
  type: "scaffold";
  want: string;
  say_ja: string;
  romaji: string;
}
export interface CorrectionMsg {
  type: "correction";
  original: string;
  fixed: string;
  note: string;
  tag: string;
}
export interface RecapMsg {
  type: "recap";
  session_id: string;
  wins: string[];
  improve: string[];
  tip: string;
  corrections: { original: string; fixed: string; note: string; tag: string }[];
  minutes: number;
  duration_secs: number;
  level_end: Level;
}

export type TutorServerMsg =
  | { type: "session_started"; session_id: string; level: Level; session_secs?: number; transcript: unknown[] }
  | { type: "stt_partial"; text: string }
  | { type: "learner_final"; turn_id: string; text: string; furigana: string }
  | { type: "learner_meta"; turn_id: string; romaji?: string | null; en?: string | null }
  | { type: "tutor_caption"; turn_id: string; delta: string; is_final: boolean; text?: string; reply_romaji?: string | null; reply_en?: string | null }
  | { type: "audio_start"; turn_id: string }
  | { type: "audio_end"; turn_id: string }
  | ScaffoldMsg
  | CorrectionMsg
  | { type: "pace"; direction: "slower" | "faster" }
  | { type: "barge_in"; at: number }
  | { type: "quota"; remaining_audio_seconds: number }
  | { type: "quota_exceeded"; kind: "audio" | "tokens" }
  | RecapMsg
  | { type: "session_end"; reason: string }
  | { type: "error"; code: string; message?: string };

export interface TutorWsHandlers {
  onMessage: (m: TutorServerMsg) => void;
  /** Binary MP3 of one spoken clause (enqueue for gapless playback). */
  onAudio: (buf: ArrayBuffer) => void;
  onClose?: () => void;
}

export interface TutorStartOptions {
  scenarioId: string | null;
  lesson?: number | null;
  uiLang: "id" | "en";
  mode?: "open_mic" | "push_to_talk";
  selfReport?: Level | null;
  saveTranscript?: boolean;
  sessionId?: string | null;
  /** Decline the live engine for this session (after `live_unavailable`). Never requests it. */
  engine?: "classic";
}

export interface TutorWsHandle {
  sendAudio: (base64: string, durationMs: number) => void;
  commit: () => void;
  hint: () => void;
  bargeIn: () => void;
  pause: () => void;
  resume: () => void;
  end: () => void;
  close: () => void;
}

export function openTutorWs(opts: TutorStartOptions, handlers: TutorWsHandlers): TutorWsHandle {
  const token = useAuthStore.getState().accessToken;
  const ws = new WebSocket(`${WS_BASE}/tutor/session`);
  ws.binaryType = "arraybuffer";

  let audioOut = 0; // mic frames sent since the last log (throttled so we don't spam per 128ms chunk)

  ws.onopen = () => {
    tlog("ws open →", `scenario=${opts.scenarioId ?? "free_talk"} lang=${opts.uiLang}`);
    if (!token) {
      handlers.onMessage({ type: "error", code: "unauthenticated" });
      ws.close();
      return;
    }
    ws.send(
      JSON.stringify({
        type: "start",
        access_token: token,
        scenario_id: opts.scenarioId ?? null,
        lesson: opts.lesson ?? null,
        ui_lang: opts.uiLang,
        mode: opts.mode ?? "open_mic",
        self_report: opts.selfReport ?? null,
        save_transcript: !!opts.saveTranscript,
        session_id: opts.sessionId ?? null,
        ...(opts.engine ? { engine: opts.engine } : {}),
      }),
    );
  };

  ws.onmessage = (ev: MessageEvent) => {
    if (typeof ev.data !== "string") {
      tlog("← audio", `${((ev.data as ArrayBuffer).byteLength / 1024).toFixed(1)}kb`);
      handlers.onAudio(ev.data as ArrayBuffer);
      return;
    }
    try {
      const m = JSON.parse(ev.data) as TutorServerMsg;
      tlog("←", m.type, summarize(m));
      handlers.onMessage(m);
    } catch {
      /* ignore malformed frame */
    }
  };

  ws.onerror = () => {
    tlog("ws error");
    handlers.onMessage({ type: "error", code: "upstream_unavailable" });
  };
  ws.onclose = (ev) => {
    tlog("ws close", `code=${ev.code} clean=${ev.wasClean}`);
    handlers.onClose?.();
  };

  const send = (o: object) => {
    if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(o));
  };
  const sendCtl = (o: { type: string }) => {
    tlog("→", o.type);
    send(o);
  };

  return {
    sendAudio: (base64, durationMs) => {
      if (++audioOut % 25 === 0) tlog("→ audio", `×${audioOut} (~${(audioOut * durationMs) / 1000}s)`);
      send({ type: "audio", audio_base64: base64, duration_ms: durationMs });
    },
    commit: () => { tlog("→ commit", `(after ${audioOut} audio frames)`); audioOut = 0; send({ type: "commit" }); },
    hint: () => sendCtl({ type: "hint" }),
    bargeIn: () => sendCtl({ type: "barge_in" }),
    pause: () => sendCtl({ type: "pause" }),
    resume: () => sendCtl({ type: "resume" }),
    end: () => sendCtl({ type: "end" }),
    close: () => {
      try {
        ws.close();
      } catch {
        /* already closing */
      }
    },
  };
}

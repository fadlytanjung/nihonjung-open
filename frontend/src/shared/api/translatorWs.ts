/**
 * Voice translator over our WebSocket proxy (`WS /translator/session`, backend doc 34).
 *
 * Turn-based two-way interpreter: declare a turn's language, stream PCM, and receive caption
 * frames (JSON) + spoken translation (binary MP3). No provider keys touch the browser (ADR-004).
 */
import { useAuthStore } from "@/store/authStore";

const BASE = import.meta.env.VITE_API_BASE_URL as string;
const WS_BASE = BASE.replace(/^http/, "ws");

export interface InterpretationMsg {
  type: "interpretation";
  turn_id: string;
  source_lang: string;
  source_text: string;
  target_lang: string;
  translated_text: string;
  romaji: string | null;
  is_final: boolean;
}

/** A persisted turn replayed from the checkpoint on resume. */
export interface TurnRecordWire {
  turn_id: string;
  speaker: string;
  source_lang: string;
  source_text: string;
  target_lang: string;
  translated_text: string;
  romaji: string | null;
  /** Short-lived signed URL to this turn's stored spoken translation (GCS). Absent if there's no
      stored audio (e.g. a same-language no-op turn, or GCS not configured). */
  audio_url?: string | null;
  ts: string;
}

export type TranslatorServerMsg =
  | { type: "session_started"; session_id: string; transcript: TurnRecordWire[] }
  | { type: "ready" }
  | { type: "partial"; source_text: string }
  | InterpretationMsg
  | { type: "audio_start"; turn_id: string }
  | { type: "audio_end"; turn_id: string }
  | { type: "turn_end"; reason: string }
  | { type: "quota"; remaining_audio_seconds: number }
  | { type: "session_end"; reason: string }
  | { type: "error"; code: string; message?: string };

export interface TranslatorWsHandlers {
  onMessage: (m: TranslatorServerMsg) => void;
  /** Binary MP3 of the translated turn (when speak_target). */
  onTargetAudio: (buf: ArrayBuffer) => void;
  onClose?: () => void;
}

export interface TranslatorWsOptions {
  uiLang: "id" | "en";
  speakTarget: boolean;
  saveTranscript?: boolean;
  domain?: string;
  /** Resume a prior conversation thread (replays its transcript). */
  sessionId?: string;
}

export interface TranslatorWsHandle {
  /** Declare a turn. `uiLang` is the user's *current* language config — sent every turn so a
      mid-session language switch takes effect immediately (the session-start `ui_lang` is only a
      default). */
  turnStart: (sourceLang: string, uiLang?: "id" | "en") => void;
  sendAudio: (base64: string, durationMs: number) => void;
  turnStop: () => void;
  end: () => void;
  close: () => void;
}

export function openTranslatorWs(
  opts: TranslatorWsOptions,
  handlers: TranslatorWsHandlers,
): TranslatorWsHandle {
  const token = useAuthStore.getState().accessToken;
  const ws = new WebSocket(`${WS_BASE}/translator/session`);
  ws.binaryType = "arraybuffer";

  ws.onopen = () => {
    if (!token) {
      handlers.onMessage({ type: "error", code: "unauthenticated" });
      ws.close();
      return;
    }
    ws.send(
      JSON.stringify({
        type: "start",
        access_token: token,
        ui_lang: opts.uiLang,
        speak_target: opts.speakTarget,
        save_transcript: !!opts.saveTranscript,
        domain: opts.domain ?? null,
        session_id: opts.sessionId ?? null,
      }),
    );
  };

  ws.onmessage = (ev: MessageEvent) => {
    if (typeof ev.data !== "string") {
      handlers.onTargetAudio(ev.data as ArrayBuffer);
      return;
    }
    try {
      handlers.onMessage(JSON.parse(ev.data) as TranslatorServerMsg);
    } catch {
      /* ignore malformed frame */
    }
  };

  ws.onerror = () => handlers.onMessage({ type: "error", code: "upstream_unavailable" });
  ws.onclose = () => handlers.onClose?.();

  const send = (o: object) => {
    if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(o));
  };

  return {
    turnStart: (sourceLang, uiLang) =>
      send({ type: "turn_start", source_lang: sourceLang, ui_lang: uiLang ?? opts.uiLang }),
    sendAudio: (base64, durationMs) => send({ type: "audio", audio_base64: base64, duration_ms: durationMs }),
    turnStop: () => send({ type: "turn_stop" }),
    end: () => send({ type: "end" }),
    close: () => {
      try {
        ws.close();
      } catch {
        /* already closing */
      }
    },
  };
}

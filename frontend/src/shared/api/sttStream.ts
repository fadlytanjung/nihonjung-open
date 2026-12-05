/**
 * Realtime speech-to-text over our WebSocket proxy (`WS /stt/stream`).
 *
 * Feature-agnostic transcription: open a stream, talk, and the server's VAD auto-commits a
 * `final` transcript when you pause (or you can `stop()` to flush early). No provider keys touch
 * the browser (ADR-004) — we relay PCM to the api, which relays to Google Speech-to-Text. Reused by kanji
 * recall today; translator / AI-speaking later.
 */
import { startPcmStream, type PcmStream } from "@/shared/audio/pcmStream";
import { useAuthStore } from "@/store/authStore";

const BASE = import.meta.env.VITE_API_BASE_URL as string;
const WS_BASE = BASE.replace(/^http/, "ws");

export type SttStreamError = "not-allowed" | "no-speech" | "unauthenticated" | "quota" | "other";

export interface SttStreamHandlers {
  onPartial?: (text: string) => void;
  onFinal: (text: string) => void;
  onError: (code: SttStreamError) => void;
}

export interface SttStreamOptions {
  language?: string;
  maxDurationSecs?: number;
  /** Recognition bias — expected vocabulary (e.g. a kanji's candidate readings). */
  keyterms?: string[];
}

export interface SttStreamHandle {
  /** Flush + commit whatever's buffered (manual "stop talking"); resolves to a `final`. */
  stop: () => void;
  /** Abort the stream without surfacing a result (e.g. component unmount). */
  cancel: () => void;
}

function mapServerError(code: unknown): SttStreamError {
  if (code === "unauthenticated") return "unauthenticated";
  if (code === "quota_exceeded") return "quota";
  return "other";
}

export async function startSttStream(
  opts: SttStreamOptions,
  handlers: SttStreamHandlers,
): Promise<SttStreamHandle> {
  const token = useAuthStore.getState().accessToken;
  if (!token) {
    handlers.onError("unauthenticated");
    throw new Error("unauthenticated");
  }

  const ws = new WebSocket(`${WS_BASE}/stt/stream`);
  let pcm: PcmStream | null = null;
  let done = false;
  let gotFinal = false;

  const teardown = () => {
    void pcm?.stop().catch(() => {});
    pcm = null;
    if (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING) ws.close();
  };

  const finish = (fn: () => void) => {
    if (done) return;
    done = true;
    fn();
    teardown();
  };

  ws.onopen = () => {
    ws.send(
      JSON.stringify({
        type: "start",
        access_token: token,
        language: opts.language ?? "ja",
        max_duration_secs: opts.maxDurationSecs ?? 30,
        ...(opts.keyterms?.length ? { keyterms: opts.keyterms } : {}),
      }),
    );
  };

  ws.onmessage = async (ev: MessageEvent<string>) => {
    let msg: { type?: string; text?: string; code?: string };
    try {
      msg = JSON.parse(ev.data);
    } catch {
      return;
    }
    switch (msg.type) {
      case "ready":
        try {
          pcm = await startPcmStream((b64, durationMs) => {
            if (ws.readyState === WebSocket.OPEN) {
              ws.send(JSON.stringify({ type: "audio", audio_base64: b64, duration_ms: durationMs }));
            }
          });
        } catch (e) {
          const reason: SttStreamError = e instanceof Error && e.message === "not-allowed" ? "not-allowed" : "other";
          finish(() => handlers.onError(reason));
        }
        break;
      case "partial":
        handlers.onPartial?.(msg.text ?? "");
        break;
      case "final": {
        gotFinal = true;
        const text = (msg.text ?? "").trim();
        finish(() => (text ? handlers.onFinal(text) : handlers.onError("no-speech")));
        break;
      }
      case "error":
        finish(() => handlers.onError(mapServerError(msg.code)));
        break;
    }
  };

  ws.onerror = () => finish(() => handlers.onError("other"));
  ws.onclose = () => {
    if (!gotFinal) finish(() => handlers.onError("other"));
  };

  return {
    stop: () => {
      if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: "stop" }));
    },
    cancel: () => finish(() => {}),
  };
}

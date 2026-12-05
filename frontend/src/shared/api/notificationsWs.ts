/**
 * Realtime notifications over our WebSocket (`WS /notifications/stream`, backend doc 35).
 *
 * Auth rides in the first `start` frame (the browser can't set WS headers, and a token in the URL
 * would get logged) — same handshake as the translator socket. The server replays unread
 * notifications on connect (`connected` frame) for catch-up, then streams live frames. This client
 * auto-reconnects with backoff so a token refresh / sleep / network blip re-establishes the stream.
 */
import { useAuthStore } from "@/store/authStore";

const BASE = import.meta.env.VITE_API_BASE_URL as string;
const WS_BASE = BASE.replace(/^http/, "ws");

/** A persisted/streamed notification (matches `NotificationService.to_wire`). */
export interface NotificationWire {
  notification_id: string;
  user_id: string;
  type: string;
  dedupe_key: string | null;
  title_key: string | null;
  body_key: string | null;
  data: Record<string, unknown> | null;
  priority: string;
  created_at: string | null;
  read_at: string | null;
}

export type NotificationServerMsg =
  | { type: "connected"; unread: NotificationWire[] }
  | { type: "ping" }
  | { type: "error"; code: string; message?: string }
  | ({ type: string; notification: NotificationWire });

export interface NotificationStreamHandlers {
  onConnected?: (unread: NotificationWire[]) => void;
  onNotification: (n: NotificationWire) => void;
}

export interface NotificationStreamHandle {
  close: () => void;
}

/**
 * Open and keep alive a notifications stream. Returns a handle whose `close()` stops reconnects.
 */
export function openNotificationsStream(handlers: NotificationStreamHandlers): NotificationStreamHandle {
  let ws: WebSocket | null = null;
  let closed = false;
  let retry = 0;
  let reconnectTimer: number | undefined;

  const connect = () => {
    if (closed) return;
    const token = useAuthStore.getState().accessToken;
    if (!token) {
      // Not logged in yet — try again shortly (login sets the token).
      reconnectTimer = window.setTimeout(connect, 1500);
      return;
    }
    ws = new WebSocket(`${WS_BASE}/notifications/stream`);

    ws.onopen = () => {
      retry = 0;
      ws?.send(JSON.stringify({ type: "start", access_token: token }));
    };

    ws.onmessage = (ev: MessageEvent) => {
      let msg: NotificationServerMsg;
      try {
        msg = JSON.parse(ev.data as string) as NotificationServerMsg;
      } catch {
        return;
      }
      if (msg.type === "connected") {
        handlers.onConnected?.((msg as { unread: NotificationWire[] }).unread ?? []);
      } else if (msg.type === "ping" || msg.type === "error") {
        // keep-alive / surfaced error — nothing to render
      } else if ("notification" in msg && msg.notification) {
        handlers.onNotification(msg.notification);
      }
    };

    ws.onclose = () => {
      ws = null;
      if (closed) return;
      // Exponential backoff capped at 30s so we don't hammer the api on a sustained outage.
      const delay = Math.min(30_000, 1000 * 2 ** retry++);
      reconnectTimer = window.setTimeout(connect, delay);
    };

    ws.onerror = () => {
      try {
        ws?.close();
      } catch {
        /* already closing */
      }
    };
  };

  connect();

  return {
    close: () => {
      closed = true;
      if (reconnectTimer) window.clearTimeout(reconnectTimer);
      try {
        ws?.close();
      } catch {
        /* already closing */
      }
    },
  };
}

# frontend/06 — WebSocket Client (voice + translator)

> The reconnecting WebSocket client shared by **AI Tutor** ([`35-feature-ai-tutor-realtime.md`](35-feature-ai-tutor-realtime.md))
> and the **Translator** ([`13-feature-translator.md`](13-feature-translator.md)). Both bridge
> mic audio up and receive JSON control frames + binary audio down, per the contract
> ([`backend/docs/10-api-contract.md`](../../backend/docs/10-api-contract.md) §6 / §6.5). No
> provider keys client-side (ADR-004) — auth is the access token in the `start` frame.

---

## 1. Shared protocol shape

Both endpoints speak the same envelope:

```mermaid
sequenceDiagram
    participant C as WS client
    participant A as api
    C->>A: connect
    C->>A: JSON type "start", access_token, ...
    loop session
        C-->>A: binary mic audio frames
        A-->>C: JSON control (transcript / interpretation / quota / ...)
        A-->>C: binary audio (tutor/target TTS)
    end
    C->>A: JSON type "end" → A closes
```

- **Up:** binary audio frames (PCM16/Opus from `MediaRecorder`/`AudioWorklet`).
- **Down:** JSON control frames (`type`-tagged) **and** binary audio (played back).
- **Auth:** access token travels in the first JSON frame, never the URL (keeps it out of
  proxy/access logs; [`backend/docs/12-security-and-quota.md`](../../backend/docs/12-security-and-quota.md) §3).

---

## 2. Core client

```ts
// shared/api/ws.ts
const WS_BASE = import.meta.env.VITE_WS_BASE_URL;

export interface WsHandlers {
  onOpen?: () => void;
  onMessage?: (msg: any) => void;          // JSON control frames
  onAudio?: (buf: ArrayBuffer) => void;    // binary audio down
  onClose?: (code: number) => void;
  onError?: (e: Event) => void;
}

export class WsClient {
  private ws?: WebSocket;
  private queue: (string | ArrayBuffer)[] = [];
  private closedByUser = false;

  constructor(private path: string, private handlers: WsHandlers) {}

  connect(startFrame: object) {
    this.closedByUser = false;
    const ws = new WebSocket(WS_BASE + this.path);
    ws.binaryType = "arraybuffer";
    ws.onopen = () => {
      ws.send(JSON.stringify(startFrame));   // start MUST be first
      this.flush();
      this.handlers.onOpen?.();
    };
    ws.onmessage = (e) => {
      if (typeof e.data === "string") this.handlers.onMessage?.(JSON.parse(e.data));
      else this.handlers.onAudio?.(e.data as ArrayBuffer);
    };
    ws.onerror = (e) => this.handlers.onError?.(e);
    ws.onclose = (e) => { this.handlers.onClose?.(e.code); };
    this.ws = ws;
  }

  send(obj: object) { this.enqueue(JSON.stringify(obj)); }
  sendAudio(buf: ArrayBuffer) { this.enqueue(buf); }
  end() { this.send({ type: "end" }); this.closedByUser = true; }
  close() { this.closedByUser = true; this.ws?.close(1000); }

  private enqueue(d: string | ArrayBuffer) {
    if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(d);
    else this.queue.push(d);                 // buffer until open (bounded — see §4)
  }
  private flush() { for (const d of this.queue) this.ws!.send(d); this.queue = []; }
}
```

> **Reconnect policy:** voice/translator sessions are short-lived and stateful upstream
> (Gemini Live). On an unexpected close we do **not** silently reconnect mid-utterance —
> instead we surface the drop to the feature hook, which offers "reconnect" and starts a fresh
> session. Auto-reconnect would replay audio into a dead upstream session. (Contrast: a future
> long-lived telemetry WS could auto-reconnect with backoff.)

---

## 3. Mic capture → frames

```ts
// shared/hooks/useMicStream.ts
export async function startMic(onFrame: (buf: ArrayBuffer) => void): Promise<() => void> {
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true },
  });
  const ctx = new AudioContext({ sampleRate: 16000 });           // match upstream expectation
  await ctx.audioWorklet.addModule("/worklets/pcm-encoder.js");  // posts PCM16 chunks
  const src = ctx.createMediaStreamSource(stream);
  const node = new AudioWorkletNode(ctx, "pcm-encoder");
  node.port.onmessage = (e) => onFrame(e.data as ArrayBuffer);
  src.connect(node);
  return () => { node.disconnect(); src.disconnect(); ctx.close(); stream.getTracks().forEach((t) => t.stop()); };
}
```

- An **AudioWorklet** (off the main thread) downsamples to 16 kHz mono PCM16 and posts fixed
  chunks → steady, low-jitter upstream frames. (`MediaRecorder`/Opus is the fallback for
  browsers without worklet support.)
- Cleanup stops tracks + closes the context so the mic indicator turns off (a11y + privacy).

---

## 4. Backpressure, buffering & limits

- **Bounded queue:** pre-open audio is buffered up to a small cap (e.g. 1–2 s); beyond that,
  drop oldest — we never grow memory unboundedly if the socket stalls.
- **`bufferedAmount` guard:** before sending audio, if `ws.bufferedAmount` exceeds a threshold,
  skip a frame (the network can't keep up; better to drop a frame than lag the conversation).
- **Quota frames** (`{type:"quota", remaining_audio_seconds}`) update the UI chip; at 0 the
  server sends `session_end` and closes — the client does not need to self-police, but it
  disables the mic immediately on `session_end`.

---

## 5. Feature hooks (thin wrappers)

```ts
// shared/api/ws.ts — typed factories
import { getAccessToken } from "@/features/auth/session";

export function useVoiceWs(h: WsHandlers) {
  const client = new WsClient("/speaking/session", h);
  return {
    start: (p: { scenarioId: string; lesson?: number }) =>
      client.connect({ type: "start", access_token: getAccessToken(),
        scenario_id: p.scenarioId, lesson: p.lesson }),
    sendBinary: (b: ArrayBuffer) => client.sendAudio(b),
    send: (m: object) => client.send(m),
    end: () => client.end(),
  };
}

export function useTranslatorWs(h: WsHandlers & { onTargetAudio?: (b: ArrayBuffer) => void }) {
  const client = new WsClient("/translator/session", { ...h, onAudio: h.onTargetAudio });
  return {
    start: (p: { direction: string; source_lang: string; ui_lang: string; speak_target: boolean; save_transcript: boolean }) =>
      client.connect({ type: "start", access_token: getAccessToken(), ...p }),
    sendBinary: (b: ArrayBuffer) => client.sendAudio(b),
    send: (m: object) => client.send(m),
    end: () => client.end(),
  };
}
```

These are consumed by `useTranslatorSession` ([`13-feature-translator.md`](13-feature-translator.md) §4)
and the speaking session hook — the features add caption/transcript state on top.

---

## 6. Audio playback (down stream)

```ts
// shared/hooks/useAudioPlayback.ts — enqueue PCM/Opus chunks, gapless playback
export function createPlayer() {
  const ctx = new AudioContext();
  let cursor = ctx.currentTime;
  return (buf: ArrayBuffer) => {
    ctx.decodeAudioData(buf.slice(0)).then((audio) => {
      const src = ctx.createBufferSource(); src.buffer = audio; src.connect(ctx.destination);
      cursor = Math.max(cursor, ctx.currentTime);
      src.start(cursor); cursor += audio.duration;       // schedule sequentially → no overlap
    });
  };
}
```

For the translator, playback of the **target** TTS is optional (`speak_target`) and defaults
off when the phone is held between two people to avoid feedback loops
([`13-feature-translator.md`](13-feature-translator.md) §10).

## 7. Open questions / to verify
- Exact upstream audio format Gemini Live expects (sample rate, PCM vs Opus) — aligns the
  worklet encoder; mirror of [`backend/docs/48-realtime-tutor-websocket.md`](../../backend/docs/48-realtime-tutor-websocket.md).
- Cloud Run WS idle/duration limits → whether a keepalive ping frame is needed.
- iOS Safari AudioWorklet + autoplay constraints (user-gesture to start AudioContext).

> Next: [`07-auth-and-session.md`](07-auth-and-session.md).

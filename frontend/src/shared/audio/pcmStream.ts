/**
 * Mic → 16kHz mono PCM16 capture for realtime STT.
 *
 * Google Speech-to-Text streaming wants raw PCM16 @ 16kHz, but MediaRecorder only emits compressed
 * webm/mp4. So we tap the Web Audio graph with an AudioWorklet that buffers ~256ms of samples,
 * converts Float32 → Int16, and hands base64 chunks back for the WS to relay. We open the
 * AudioContext at 16kHz so no resampling is needed (honored by all current mobile/desktop
 * browsers); the worklet just batches and quantizes.
 */

const TARGET_RATE = 16000;

// Inlined worklet module — registered from a Blob URL so there's no separate public asset.
// It linearly **resamples to 16kHz** using the context's real `sampleRate`: requesting a 16kHz
// AudioContext isn't honored on every device (macOS Chrome often runs 48kHz), and sending 48kHz
// samples that the STT reads as 16kHz pitch-shifts the audio into garbage ("ima"→"マ"). Doing
// the conversion here — keyed off the actual rate — makes the wire format correct regardless.
const WORKLET_SRC = `
class PCMWorklet extends AudioWorkletProcessor {
  constructor() {
    super();
    this._ratio = sampleRate / ${TARGET_RATE};  // e.g. 48000/16000 = 3
    this._buf = new Float32Array(0);             // pending input samples (context rate)
    this._read = 0;                              // fractional read cursor into _buf
    this._emit = [];                             // accumulated Int16 output samples
    this._flush = 2048;                          // ~128ms at 16kHz
    // The context is REUSED across recordings, so clear any leftover samples at the start of each
    // new recording — otherwise a fragment of the previous utterance prepends to the next one.
    this.port.onmessage = (e) => {
      if (e.data === 'reset') { this._buf = new Float32Array(0); this._read = 0; this._emit = []; }
    };
  }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (!ch || !ch.length) return true;
    const merged = new Float32Array(this._buf.length + ch.length);
    merged.set(this._buf, 0);
    merged.set(ch, this._buf.length);
    this._buf = merged;
    while (this._read + 1 < this._buf.length) {
      const i = Math.floor(this._read);
      const frac = this._read - i;
      const s = this._buf[i] * (1 - frac) + this._buf[i + 1] * frac;
      const c = Math.max(-1, Math.min(1, s));
      this._emit.push(c < 0 ? c * 0x8000 : c * 0x7fff);
      this._read += this._ratio;
    }
    const drop = Math.floor(this._read);
    if (drop > 0) { this._buf = this._buf.slice(drop); this._read -= drop; }
    if (this._emit.length >= this._flush) {
      this.port.postMessage(Int16Array.from(this._emit).buffer);
      this._emit = [];
    }
    return true;
  }
}
registerProcessor('pcm-worklet', PCMWorklet);
`;

function int16BufferToBase64(buffer: ArrayBuffer): string {
  const bytes = new Uint8Array(buffer);
  let binary = "";
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunk));
  }
  return btoa(binary);
}

export interface PcmStream {
  /** Stop capture and release the mic + audio graph. Idempotent. */
  stop: () => Promise<void>;
}

export const pcmStreamSupported = (): boolean =>
  typeof window !== "undefined"
  && typeof AudioWorkletNode !== "undefined"
  && !!navigator.mediaDevices?.getUserMedia;

// ── ONE persistent AudioContext, FRESH worklet node per recording ─────────────────────────────
// Tap-to-talk records many short turns per session. Two failure modes to avoid:
//  1. A new `AudioContext` per tap churns through Chrome's ~6-context cap → after a handful of
//     turns `new AudioContext()` fails and the mic silently never opens (stuck recording). So the
//     CONTEXT is built once and reused (kept running — suspend()/resume() needs a user gesture the
//     next tap can't reliably provide after `await getUserMedia`).
//  2. REUSING one worklet node across recordings (connect/disconnect the source) is unreliable —
//     on some browsers a worklet stops pulling after its input is disconnected and reconnected, so
//     later turns capture nothing ("tap and talk, not recognizing"). So each recording gets a
//     FRESH node (+ source + muted sink), all torn down on stop. Nodes are cheap; the context isn't.
let _ctx: AudioContext | null = null;
let _moduleReady: Promise<void> | null = null;

async function micContext(): Promise<AudioContext> {
  if (!_ctx || _ctx.state === "closed") {
    _ctx = new AudioContext({ sampleRate: TARGET_RATE });
    const url = URL.createObjectURL(new Blob([WORKLET_SRC], { type: "application/javascript" }));
    _moduleReady = _ctx.audioWorklet.addModule(url).finally(() => URL.revokeObjectURL(url));
  }
  await _moduleReady;
  if (_ctx.state === "suspended") await _ctx.resume().catch(() => {});
  return _ctx;
}

/**
 * Start streaming mic PCM. `onChunk` fires ~every 128ms with a base64 PCM16 frame and its
 * duration in ms (used for server-side quota metering). Rejects with `"not-allowed"` if the
 * mic permission is denied, `"other"` otherwise. The audio context is reused across calls; the
 * worklet node is fresh each call.
 */
export async function startPcmStream(
  onChunk: (base64: string, durationMs: number) => void,
): Promise<PcmStream> {
  let stream: MediaStream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      video: false,
    });
  } catch (e) {
    const name = e instanceof Error ? e.name : "";
    throw new Error(name === "NotAllowedError" || name === "PermissionDeniedError" ? "not-allowed" : "other");
  }

  let source: MediaStreamAudioSourceNode | null = null;
  let node: AudioWorkletNode | null = null;
  let sink: GainNode | null = null;
  let stopped = false;
  const cleanup = async () => {
    if (stopped) return;
    stopped = true;
    for (const n of [source, node, sink]) {
      try {
        n?.disconnect();
      } catch {
        /* already disconnected */
      }
    }
    if (node) node.port.onmessage = null;
    source = node = sink = null;
    stream.getTracks().forEach((t) => t.stop()); // releases the mic indicator each turn
    // The shared context is left RUNNING (not closed, not suspended) for the next recording.
  };

  try {
    const ctx = await micContext();
    if (stopped) return { stop: cleanup }; // stopped before the context was ready
    source = ctx.createMediaStreamSource(stream);
    node = new AudioWorkletNode(ctx, "pcm-worklet");
    node.port.onmessage = (ev: MessageEvent<ArrayBuffer>) => {
      const buf = ev.data;
      // Output is always 16kHz Int16 (the worklet resamples), so 16 samples per ms.
      const samples = buf.byteLength / 2;
      onChunk(int16BufferToBase64(buf), Math.round(samples / (TARGET_RATE / 1000)));
    };
    // Worklets need a graph sink to pull; route through a muted gain so nothing is audible.
    sink = ctx.createGain();
    sink.gain.value = 0;
    source.connect(node);
    node.connect(sink);
    sink.connect(ctx.destination);
  } catch (e) {
    await cleanup();
    throw e instanceof Error ? e : new Error("other");
  }

  return { stop: cleanup };
}

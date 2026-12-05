/**
 * Open-mic audio for the live tutor (spec 004c, design §5): one continuous capture for the whole
 * session and a PCM player that can be cut instantly.
 *
 * Capture: `getUserMedia` with echo cancellation → a worklet that resamples to 16 kHz and emits
 * 40 ms PCM16 frames. Opened once per session — the tap-to-talk bugs of 2026-06 all came from
 * starting and stopping capture between turns.
 *
 * Playback: 24 kHz PCM16 chunks scheduled back to back, routed through a MediaStream into an
 * `<audio>` element. Spike S1 measured this path as the one whose output the browser's echo
 * canceller removes best (24 dB on the owner's Mac), which is what lets the mic stay open.
 * The player is also the only clock for "how much did the learner hear": the model sends audio
 * about ten times faster than real time.
 */
const IN_RATE = 16000;
const OUT_RATE = 24000;
const FRAME_SAMPLES = 640; // 40 ms at 16 kHz
const DUCK_LEVEL = 0.2; // tutor volume while the learner seems to be talking over it

const WORKLET = `
class Pcm16k extends AudioWorkletProcessor {
  constructor() {
    super();
    this.ratio = sampleRate / ${IN_RATE};
    this.pos = 0;
    this.out = new Int16Array(${FRAME_SAMPLES});
    this.n = 0;
  }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (!ch) return true;
    while (this.pos < ch.length) {
      const i = Math.floor(this.pos), f = this.pos - i;
      const a = ch[i], b = i + 1 < ch.length ? ch[i + 1] : a;
      const v = Math.max(-1, Math.min(1, a + (b - a) * f));
      this.out[this.n++] = v < 0 ? v * 0x8000 : v * 0x7fff;
      if (this.n === ${FRAME_SAMPLES}) {
        this.port.postMessage(this.out.buffer.slice(0));
        this.n = 0;
      }
      this.pos += this.ratio;
    }
    this.pos -= ch.length;
    return true;
  }
}
registerProcessor("pcm-16k", Pcm16k);
`;

export const duplexSupported = (): boolean =>
  typeof window !== "undefined" &&
  typeof AudioWorkletNode !== "undefined" &&
  !!navigator.mediaDevices?.getUserMedia;

export interface Capture {
  setMuted(muted: boolean): void;
  stop(): void;
}

/** Start the session's microphone. Rejects with Error("not-allowed") when permission is denied. */
export async function startCapture(onFrame: (pcm16: ArrayBuffer) => void): Promise<Capture> {
  let stream: MediaStream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
  } catch (e) {
    const denied = e instanceof DOMException && (e.name === "NotAllowedError" || e.name === "SecurityError");
    throw new Error(denied ? "not-allowed" : "mic-error");
  }
  const Ctor = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
  const ctx = new Ctor();
  const url = URL.createObjectURL(new Blob([WORKLET], { type: "application/javascript" }));
  try {
    await ctx.audioWorklet.addModule(url);
  } finally {
    URL.revokeObjectURL(url);
  }
  if (ctx.state === "suspended") await ctx.resume().catch(() => {});
  const source = ctx.createMediaStreamSource(stream);
  const node = new AudioWorkletNode(ctx, "pcm-16k");
  const sink = ctx.createGain();
  sink.gain.value = 0; // the worklet must be pulled by the graph, but the mic must never be heard
  let muted = false;
  node.port.onmessage = (e: MessageEvent<ArrayBuffer>) => {
    if (!muted) onFrame(e.data);
  };
  source.connect(node).connect(sink).connect(ctx.destination);

  return {
    setMuted(m) {
      muted = m;
    },
    stop() {
      node.port.onmessage = null;
      source.disconnect();
      node.disconnect();
      stream.getTracks().forEach((t) => t.stop());
      void ctx.close().catch(() => {});
    },
  };
}

export interface PcmPlayer {
  /** Queue one 24 kHz PCM16 chunk of the given tutor line. */
  enqueue(turnId: string, pcm16: ArrayBuffer): void;
  /** The server finished sending this line; `onDrained` fires when its last chunk has played. */
  endTurn(turnId: string): void;
  /** Stop everything now. Returns the line that was cut and how much of it had played. */
  clear(): { turnId: string; playedMs: number } | null;
  /** True while tutor audio is audible. */
  isPlaying(): boolean;
  /** Lower the tutor's voice at once (the learner started talking); `unduck` restores it. */
  duck(): void;
  unduck(): void;
  onDrained: ((turnId: string, playedMs: number) => void) | null;
  close(): void;
}

/** Create the player inside a user gesture (the Start tap), so iOS lets it make sound. */
export function createPcmPlayer(): PcmPlayer {
  const Ctor = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
  const ctx = new Ctor();
  const gain = ctx.createGain();
  const dest = ctx.createMediaStreamDestination();
  gain.connect(dest);
  const el = new Audio();
  el.autoplay = true;
  el.setAttribute("playsinline", "");
  el.srcObject = dest.stream;
  // If the element is not allowed to play, fall back to the context's own output: audible, but
  // with weaker echo cancellation.
  void el.play().catch(() => gain.connect(ctx.destination));
  void ctx.resume().catch(() => {});

  let sources: AudioBufferSourceNode[] = [];
  let turnId: string | null = null;
  let turnStart = 0; // ctx time the current line started playing
  let cursor = 0; // ctx time the next chunk starts
  let scheduledMs = 0;
  let ended = false; // the server said this line is complete

  const playedMs = () =>
    turnId === null ? 0 : Math.max(0, Math.min(scheduledMs, (ctx.currentTime - turnStart) * 1000));

  const player: PcmPlayer = {
    onDrained: null,
    enqueue(id, pcm16) {
      if (id !== turnId) {
        turnId = id;
        ended = false;
        scheduledMs = 0;
        cursor = Math.max(cursor, ctx.currentTime + 0.06); // a small jitter buffer
        turnStart = cursor;
      }
      const ints = new Int16Array(pcm16);
      if (!ints.length) return;
      const buf = ctx.createBuffer(1, ints.length, OUT_RATE);
      const ch = buf.getChannelData(0);
      for (let i = 0; i < ints.length; i++) ch[i] = ints[i] / 0x8000;
      const src = ctx.createBufferSource();
      src.buffer = buf;
      src.connect(gain);
      const at = Math.max(cursor, ctx.currentTime);
      src.start(at);
      cursor = at + buf.duration;
      scheduledMs += buf.duration * 1000;
      sources.push(src);
      src.onended = () => {
        sources = sources.filter((s) => s !== src);
        if (ended && sources.length === 0 && turnId === id) {
          const ms = scheduledMs;
          turnId = null;
          player.onDrained?.(id, ms);
        }
      };
    },
    endTurn(id) {
      if (id !== turnId) return;
      ended = true;
      if (sources.length === 0) {
        const ms = scheduledMs;
        turnId = null;
        player.onDrained?.(id, ms);
      }
    },
    isPlaying() {
      return sources.length > 0;
    },
    duck() {
      gain.gain.cancelScheduledValues(ctx.currentTime);
      gain.gain.setTargetAtTime(DUCK_LEVEL, ctx.currentTime, 0.02); // ~60 ms to 20 %
    },
    unduck() {
      gain.gain.cancelScheduledValues(ctx.currentTime);
      gain.gain.setTargetAtTime(1, ctx.currentTime, 0.08);
    },
    clear() {
      const cut = turnId === null ? null : { turnId, playedMs: playedMs() };
      for (const s of sources) {
        s.onended = null;
        try {
          s.stop();
        } catch {
          /* already stopped */
        }
      }
      sources = [];
      turnId = null;
      cursor = 0;
      return cut;
    },
    close() {
      player.clear();
      el.pause();
      el.srcObject = null;
      void ctx.close().catch(() => {});
    },
  };
  return player;
}

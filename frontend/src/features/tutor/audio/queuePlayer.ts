/**
 * Gapless, ordered MP3 queue player for the AI Tutor (FE 35 §5).
 *
 * The tutor's reply arrives clause-by-clause as separate MP3 buffers; we schedule each to start
 * exactly when the previous ends (cursor tracking) so it sounds like one continuous voice. `flush`
 * is the **barge-in primitive**: it stops everything playing/queued instantly. Decodes are chained
 * so playback order matches enqueue order even though `decodeAudioData` is async.
 *
 * Its own AudioContext, independent of the 16 kHz mic capture context (`pcmStream`).
 */
type WebkitWindow = Window & { webkitAudioContext?: typeof AudioContext };

export interface TutorPlayer {
  /** Decode + schedule one clause MP3 to play gaplessly after the previous one. */
  enqueue: (buf: ArrayBuffer) => void;
  /** Stop + drop everything (barge-in, or when the learner taps to talk over a residual tail). */
  flush: () => void;
  /** Call synchronously inside a user gesture so iOS allows later autoplay. */
  unlock: () => void;
  close: () => Promise<void>;
}

export function createTutorPlayer(): TutorPlayer {
  let ctx: AudioContext | null = null;
  let playHead = 0; // absolute ctx time the next clause should start at
  let chain: Promise<void> = Promise.resolve();
  let generation = 0; // bumped on flush to drop in-flight decodes
  const sources = new Set<AudioBufferSourceNode>();

  const context = (): AudioContext | null => {
    if (ctx) return ctx;
    const Ctor = window.AudioContext || (window as WebkitWindow).webkitAudioContext;
    if (!Ctor) return null;
    try {
      ctx = new Ctor();
    } catch {
      ctx = null;
    }
    return ctx;
  };

  const unlock = (): void => {
    const c = context();
    if (!c) return;
    if (c.state === "suspended") void c.resume().catch(() => {});
    try {
      const buf = c.createBuffer(1, 1, 22050);
      const src = c.createBufferSource();
      src.buffer = buf;
      src.connect(c.destination);
      src.start(0);
    } catch {
      /* non-fatal */
    }
  };

  const enqueue = (buf: ArrayBuffer): void => {
    const c = context();
    if (!c) return;
    const myGen = generation;
    chain = chain
      .then(async () => {
        if (myGen !== generation) return; // flushed before we got here
        let decoded: AudioBuffer;
        try {
          decoded = await c.decodeAudioData(buf.slice(0));
        } catch {
          return; // skip an undecodable clause; the caption still teaches
        }
        if (myGen !== generation) return;
        if (c.state === "suspended") await c.resume().catch(() => {});
        const startAt = Math.max(c.currentTime, playHead);
        const src = c.createBufferSource();
        src.buffer = decoded;
        src.connect(c.destination);
        src.onended = () => sources.delete(src);
        sources.add(src);
        try {
          src.start(startAt);
        } catch {
          return;
        }
        playHead = startAt + decoded.duration;
      })
      .catch(() => {});
  };

  const flush = (): void => {
    generation += 1;
    for (const s of sources) {
      try {
        s.stop();
      } catch {
        /* already stopped */
      }
    }
    sources.clear();
    playHead = 0;
  };

  const close = async (): Promise<void> => {
    flush();
    try {
      await ctx?.close();
    } catch {
      /* already closed */
    }
    ctx = null;
  };

  return { enqueue, flush, unlock, close };
}

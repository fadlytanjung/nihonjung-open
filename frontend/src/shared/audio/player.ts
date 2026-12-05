/**
 * Translator TTS playback — reliable on desktop and iOS, for both live autoplay and history replay.
 *
 *  • **Live spoken translation → Web Audio.** It arrives async (after STT → translate → synth),
 *    long after the mic tap, so iOS Safari gates a late `.play()`. We keep one shared
 *    `AudioContext`, `resume()` it on the mic-tap gesture (`unlockAudio`), and decode+play the MP3
 *    buffer through it — solid on iOS *and* desktop, no fetch/CORS (the bytes come over the WS).
 *  • **History replay → a fresh `<audio>` element per tap.** Replay is always a user gesture (no
 *    autoplay gate), and a media element streams the cross-origin GCS URL **without CORS**
 *    (`fetch()` + `decodeAudioData` would need bucket CORS). A fresh element per call avoids the
 *    shared-element state bugs that previously broke desktop autoplay.
 *
 * The mic capture opens its own short-lived 16 kHz `AudioContext` (`pcmStream`); this playback
 * context is independent.
 */

type WebkitWindow = Window & { webkitAudioContext?: typeof AudioContext };

let ctx: AudioContext | null = null;
let currentSource: AudioBufferSourceNode | null = null;
let currentEl: HTMLAudioElement | null = null;

function context(): AudioContext | null {
  if (ctx) return ctx;
  const Ctor = window.AudioContext || (window as WebkitWindow).webkitAudioContext;
  if (!Ctor) return null;
  try {
    ctx = new Ctor();
  } catch {
    ctx = null;
  }
  return ctx;
}

/**
 * Unlock playback. Call **synchronously inside a user gesture** (the mic-tap handler) before any
 * async work, so the async live TTS can play on iOS. Resumes the shared context and ticks a silent
 * buffer (what actually flips iOS from "suspended" → "running"). Cheap + safe to call every tap.
 */
export function unlockAudio(): void {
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
    /* non-fatal — playback resumes the context again before starting */
  }
}

function stopCurrentSource(): void {
  if (currentSource) {
    try {
      currentSource.stop();
    } catch {
      /* already stopped */
    }
    currentSource = null;
  }
}

/** Play an MP3 via a fresh media element (CORS-free). `revoke` cleans up a blob URL when done. */
function playElement(url: string, revoke: boolean): Promise<void> {
  if (currentEl) {
    try {
      currentEl.pause();
    } catch {
      /* ignore */
    }
  }
  const a = new Audio();
  currentEl = a;
  a.src = url;
  return new Promise((resolve) => {
    const done = () => {
      if (revoke) URL.revokeObjectURL(url);
      if (currentEl === a) currentEl = null;
      resolve();
    };
    a.onended = done;
    a.onerror = done;
    void a.play().catch(done);
  });
}

/**
 * Decode + play one live MP3 buffer through the shared context. Falls back to a media element on
 * any decode/play failure. Resolves when playback finishes (or fails) — never throws into the WS
 * handler.
 */
export async function playMp3(buf: ArrayBuffer): Promise<void> {
  const c = context();
  if (c) {
    if (c.state === "suspended") await c.resume().catch(() => {});
    try {
      // decodeAudioData detaches its input → decode a COPY so the caller keeps the original buffer
      // (cached per-turn for replay).
      const decoded = await c.decodeAudioData(buf.slice(0));
      stopCurrentSource();
      return await new Promise<void>((resolve) => {
        const src = c.createBufferSource();
        src.buffer = decoded;
        src.connect(c.destination);
        src.onended = () => {
          if (currentSource === src) currentSource = null;
          resolve();
        };
        currentSource = src;
        try {
          src.start(0);
        } catch {
          resolve();
        }
      });
    } catch {
      /* fall through to a media element */
    }
  }
  return playElement(URL.createObjectURL(new Blob([buf], { type: "audio/mpeg" })), true);
}

/**
 * Play a stored MP3 URL (a GCS clip for history replay). Always invoked from a user tap, so the
 * media element plays without an autoplay gate and needs no CORS for the cross-origin signed URL.
 */
export function playUrl(url: string): Promise<void> {
  return playElement(url, false);
}

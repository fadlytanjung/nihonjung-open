/** Tiny Web Audio chimes — no asset files, unlocks on first user gesture (iOS-safe). */

let ctx: AudioContext | null = null;

function audioCtx(): AudioContext | null {
  if (typeof window === "undefined") return null;
  try {
    ctx ??= new AudioContext();
    void ctx.resume();
    return ctx;
  } catch {
    return null;
  }
}

function reduced(): boolean {
  return typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function tone(
  freq: number,
  duration: number,
  opts: { type?: OscillatorType; gain?: number; when?: number; slideTo?: number } = {},
): void {
  const c = audioCtx();
  if (!c) return;
  const { type = "sine", gain = 0.12, when = 0, slideTo } = opts;
  const t0 = c.currentTime + when;
  const osc = c.createOscillator();
  const g = c.createGain();
  osc.type = type;
  osc.frequency.setValueAtTime(freq, t0);
  if (slideTo != null) osc.frequency.exponentialRampToValueAtTime(slideTo, t0 + duration);
  g.gain.setValueAtTime(gain, t0);
  g.gain.exponentialRampToValueAtTime(0.001, t0 + duration);
  osc.connect(g);
  g.connect(c.destination);
  osc.start(t0);
  osc.stop(t0 + duration + 0.02);
}

export type Sfx = "tap" | "correct" | "wrong" | "progress" | "complete" | "streak";

export function playSfx(kind: Sfx): void {
  if (reduced()) return;
  switch (kind) {
    case "tap":
      tone(520, 0.04, { gain: 0.07 });
      break;
    case "correct":
      tone(523, 0.1, { gain: 0.1 });
      tone(659, 0.14, { gain: 0.1, when: 0.08 });
      tone(784, 0.18, { gain: 0.08, when: 0.16 });
      break;
    case "wrong":
      tone(280, 0.18, { type: "triangle", gain: 0.09, slideTo: 180 });
      break;
    case "progress":
      tone(380, 0.07, { gain: 0.06, slideTo: 720 });
      break;
    case "complete":
      tone(392, 0.12, { gain: 0.09 });
      tone(494, 0.12, { gain: 0.09, when: 0.1 });
      tone(587, 0.16, { gain: 0.09, when: 0.2 });
      tone(784, 0.22, { gain: 0.07, when: 0.32 });
      break;
    case "streak":
      tone(330, 0.08, { type: "triangle", gain: 0.07 });
      tone(440, 0.1, { gain: 0.09, when: 0.06 });
      tone(554, 0.12, { gain: 0.1, when: 0.14 });
      tone(659, 0.14, { gain: 0.09, when: 0.24 });
      tone(880, 0.2, { type: "triangle", gain: 0.06, when: 0.36 });
      break;
  }
}

/** Prime AudioContext during a tap/click so later SFX aren't blocked on iOS. */
export function primeAudio(): void {
  void audioCtx()?.resume();
}

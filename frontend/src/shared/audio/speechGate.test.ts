import { describe, expect, it } from "vitest";

import { createSpeechGate, frameDb } from "./speechGate";

const feed = (gate: ReturnType<typeof createSpeechGate>, dbs: number[]) => dbs.map((d) => gate.push(d));

describe("frameDb", () => {
  it("measures a frame's level in dBFS", () => {
    expect(frameDb(new Int16Array(640))).toBe(-120);
    expect(frameDb(new Int16Array(640).fill(32767))).toBeCloseTo(0, 0);
    expect(frameDb(new Int16Array(640).fill(3277))).toBeCloseTo(-20, 0);
  });
});

describe("createSpeechGate", () => {
  it("AC-004c-6: a voice is detected after three loud frames (120 ms), not on one", () => {
    const g = createSpeechGate();
    feed(g, Array(20).fill(-58)); // a quiet room
    expect(feed(g, [-25, -25])).toEqual([null, null]);
    expect(g.push(-25)).toBe("speech");
    expect(g.speaking).toBe(true);
  });

  it("a single click or cough does not count", () => {
    const g = createSpeechGate();
    feed(g, Array(20).fill(-58));
    expect(feed(g, [-20, -58, -20, -58, -20, -58])).toEqual([null, null, null, null, null, null]);
  });

  it("echo residue at room level never counts as speech (spike S1: about -56 dBFS)", () => {
    const g = createSpeechGate();
    expect(feed(g, Array(200).fill(-56)).filter(Boolean)).toEqual([]);
    expect(feed(g, Array(50).fill(-50)).filter(Boolean)).toEqual([]); // below the absolute minimum
  });

  it("follows a noisier room up, so steady noise stops counting", () => {
    const g = createSpeechGate({ minSpeechDb: -80 });
    feed(g, Array(20).fill(-60));
    const out = feed(g, Array(300).fill(-49)); // a fan switched on: loud at first…
    expect(out[out.length - 1]).toBeNull();
    expect(g.floorDb).toBeLessThan(-49);
  });

  it("ends after a short hangover of quiet frames", () => {
    const g = createSpeechGate();
    feed(g, Array(20).fill(-58));
    feed(g, Array(5).fill(-25));
    expect(feed(g, Array(7).fill(-58)).filter(Boolean)).toEqual([]);
    expect(g.push(-58)).toBe("quiet");
  });

  it("digital silence from noise suppression does not make every sound speech", () => {
    const g = createSpeechGate();
    feed(g, Array(100).fill(-120));
    expect(g.floorDb).toBe(-70);
    expect(feed(g, [-50, -50, -50]).filter(Boolean)).toEqual([]);
  });
});

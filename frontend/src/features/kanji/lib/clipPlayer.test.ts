import { describe, expect, it, vi } from "vitest";

import { createClipPlayer, type ClipHandle } from "./clipPlayer";

/** A controllable stand-in for one fetch: the test decides when (and whether) it resolves. */
function deferred<T>() {
  let resolve!: (v: T) => void;
  let reject!: (e: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

function setup() {
  const fetches: { text: string; d: ReturnType<typeof deferred<string>> }[] = [];
  const clips: (ClipHandle & { src: string; started: boolean; stopped: boolean; end: () => void })[] = [];
  const states: (string | null)[] = [];
  const errors: unknown[] = [];
  const player = createClipPlayer<string>({
    fetchClip: (text) => {
      const d = deferred<string>();
      fetches.push({ text, d });
      return d.promise;
    },
    startClip: (src, onEnd) => {
      const clip = {
        src,
        started: true,
        stopped: false,
        stop() {
          this.stopped = true;
        },
        end: onEnd,
      };
      clips.push(clip);
      return Promise.resolve(clip);
    },
    onChange: (key) => states.push(key),
    onError: (e) => errors.push(e),
  });
  const audible = () => clips.filter((c) => !c.stopped).map((c) => c.src);
  return { player, fetches, clips, states, errors, audible };
}

const tick = () => new Promise((r) => setTimeout(r, 0));

describe("createClipPlayer", () => {
  it("AC-001-10: a double tap plays the clip once", async () => {
    const t = setup();
    void t.player.play("ひと", "primary");
    void t.player.play("ひと", "primary");
    expect(t.fetches).toHaveLength(1); // the second tap joins the request in flight
    t.fetches[0].d.resolve("clip:ひと");
    await tick();
    expect(t.clips).toHaveLength(1);
    expect(t.audible()).toEqual(["clip:ひと"]);
  });

  it("AC-001-10: tapping another button plays only the last one asked for", async () => {
    const t = setup();
    void t.player.play("ひと", "primary");
    void t.player.play("にんき", "vocab-1");
    t.fetches[1].d.resolve("clip:にんき");
    await tick();
    t.fetches[0].d.resolve("clip:ひと"); // the stale request finishes late
    await tick();
    expect(t.audible()).toEqual(["clip:にんき"]);
    expect(t.states.at(-1)).toBe("vocab-1");
  });

  it("AC-001-10: a new tap stops the clip that is playing", async () => {
    const t = setup();
    void t.player.play("ひと", "primary");
    t.fetches[0].d.resolve("clip:ひと");
    await tick();
    void t.player.play("にんき", "vocab-1");
    t.fetches[1].d.resolve("clip:にんき");
    await tick();
    expect(t.clips[0].stopped).toBe(true);
    expect(t.audible()).toEqual(["clip:にんき"]);
  });

  it("AC-001-11: a replay of the same text does not fetch again", async () => {
    const t = setup();
    void t.player.play("ひと", "primary");
    t.fetches[0].d.resolve("clip:ひと");
    await tick();
    t.clips[0].end();
    expect(t.states.at(-1)).toBeNull();
    void t.player.play("ひと", "primary");
    await tick();
    expect(t.fetches).toHaveLength(1);
    expect(t.clips).toHaveLength(2);
  });

  it("AC-001-12: a failed fetch reports the error, plays nothing, and can be retried", async () => {
    const t = setup();
    void t.player.play("ひと", "primary");
    t.fetches[0].d.reject(new Error("503"));
    await tick();
    expect(t.clips).toHaveLength(0);
    expect(t.errors).toHaveLength(1);
    expect(t.states.at(-1)).toBeNull();
    void t.player.play("ひと", "primary"); // the failure was not cached
    expect(t.fetches).toHaveLength(2);
  });

  it("AC-001-12: an error from a stale request is not shown", async () => {
    const t = setup();
    void t.player.play("ひと", "primary");
    void t.player.play("にんき", "vocab-1");
    t.fetches[0].d.reject(new Error("aborted"));
    await tick();
    expect(t.errors).toHaveLength(0);
    expect(t.states.at(-1)).toBe("vocab-1");
  });

  it("AC-001-13: empty text is ignored", async () => {
    const t = setup();
    await t.player.play("  ", "primary");
    expect(t.fetches).toHaveLength(0);
    expect(t.states).toHaveLength(0);
  });

  it("dispose stops playback and ignores late results", async () => {
    const t = setup();
    const release = vi.fn();
    const player = createClipPlayer<string>({
      fetchClip: () => Promise.resolve("clip"),
      startClip: () => Promise.resolve({ stop: vi.fn() }),
      onChange: () => {},
      onError: () => {},
      releaseClip: release,
    });
    await player.play("ひと", "primary");
    player.dispose();
    expect(release).toHaveBeenCalledWith("clip");
    void t.player.play("ひと", "primary");
    t.player.dispose();
    t.fetches[0].d.resolve("clip:ひと");
    await tick();
    expect(t.clips).toHaveLength(0);
  });
});

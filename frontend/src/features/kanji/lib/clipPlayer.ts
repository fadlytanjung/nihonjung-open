/**
 * Plays short reading clips one at a time (spec 001, frontend/docs/27 §7b).
 *
 * The rule is "the last tap wins": every `play` takes a new ticket, and a fetch or a clip
 * that belongs to an older ticket is dropped when it comes back. That is what stops two taps
 * from producing two overlapping voices. Fetched clips are kept per text, so a replay is
 * instant and costs no request; a failed fetch is never kept.
 *
 * Browser APIs (`fetch`, `Audio`) are injected, so the ordering logic is tested in plain Node
 * (`clipPlayer.test.ts`).
 */
export interface ClipHandle {
  stop(): void;
}

export interface ClipPlayerDeps<Clip> {
  /** Fetch the clip for `text`. Rejects on failure. */
  fetchClip(text: string): Promise<Clip>;
  /** Start playback; call `onEnd` when the clip finishes by itself. Rejects if it cannot play. */
  startClip(clip: Clip, onEnd: () => void): Promise<ClipHandle>;
  /** The key of the button that is loading or playing, or null when idle. */
  onChange(playingKey: string | null): void;
  /** The current request failed. Never called for a request that was superseded. */
  onError(error: unknown): void;
  /** Free a cached clip (e.g. revoke an object URL) on dispose. */
  releaseClip?(clip: Clip): void;
}

export interface ClipPlayer {
  play(text: string, key: string): Promise<void>;
  stop(): void;
  dispose(): void;
}

export function createClipPlayer<Clip>(deps: ClipPlayerDeps<Clip>): ClipPlayer {
  const cache = new Map<string, Clip>();
  const inFlight = new Map<string, Promise<Clip>>();
  let ticket = 0;
  let current: ClipHandle | null = null;
  let disposed = false;

  function load(text: string): Promise<Clip> {
    const cached = cache.get(text);
    if (cached !== undefined) return Promise.resolve(cached);
    let pending = inFlight.get(text);
    if (!pending) {
      pending = deps
        .fetchClip(text)
        .then((clip) => {
          if (disposed) deps.releaseClip?.(clip);
          else cache.set(text, clip);
          return clip;
        })
        .finally(() => inFlight.delete(text));
      inFlight.set(text, pending);
    }
    return pending;
  }

  function silence(): void {
    current?.stop();
    current = null;
  }

  async function play(rawText: string, key: string): Promise<void> {
    const text = rawText.trim();
    if (!text || disposed) return;
    const mine = ++ticket;
    const stale = () => disposed || mine !== ticket;
    silence();
    deps.onChange(key);
    try {
      const clip = await load(text);
      if (stale()) return;
      const handle = await deps.startClip(clip, () => {
        if (stale()) return;
        current = null;
        deps.onChange(null);
      });
      if (stale()) {
        handle.stop();
        return;
      }
      current = handle;
    } catch (error) {
      if (stale()) return;
      deps.onChange(null);
      deps.onError(error);
    }
  }

  return {
    play,
    stop() {
      ticket += 1;
      silence();
      if (!disposed) deps.onChange(null);
    },
    dispose() {
      disposed = true;
      ticket += 1;
      silence();
      if (deps.releaseClip) for (const clip of cache.values()) deps.releaseClip(clip);
      cache.clear();
    },
  };
}

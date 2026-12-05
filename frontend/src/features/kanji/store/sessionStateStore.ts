import { create } from "zustand";

interface KanjiSessionState {
  done: boolean;
  completedCount: number;
  queueKey: string;
  index: number;
  setDone: (count: number, queueKey: string) => void;
  setProgress: (index: number, queueKey: string) => void;
  /** Start (or resume) an active session for `queueKey` at `index`, clearing any stale "done". */
  begin: (index: number, queueKey: string) => void;
  reset: () => void;
}

/**
 * Module-level store (no persist) so session progress survives tab navigation.
 * Resets on page reload, which is the right granularity for a study session.
 *
 * Holds both the "done" flag and the current card index so that navigating away
 * mid-session and returning lands on the same card, not card 1.
 *
 * `done` is sticky ONLY for a real completion (completedCount > 0) — see useReviewSession.
 * It is never set for a merely-empty due set, so a transient empty response can't latch a
 * "complete/empty" screen and hide cards the server later reports as due.
 */
export const useKanjiSessionState = create<KanjiSessionState>()((set) => ({
  done: false,
  completedCount: 0,
  queueKey: "",
  index: 0,
  setDone: (count, queueKey) => set({ done: true, completedCount: count, queueKey }),
  setProgress: (index, queueKey) => set({ index, queueKey }),
  begin: (index, queueKey) => set({ done: false, completedCount: 0, index, queueKey }),
  reset: () => set({ done: false, completedCount: 0, queueKey: "", index: 0 }),
}));

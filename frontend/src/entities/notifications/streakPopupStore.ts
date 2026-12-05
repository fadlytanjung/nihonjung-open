import { create } from "zustand";

/**
 * The currently-presented streak celebration. Fed by the notification stream
 * (`streak.earned` frame) and rendered by the global `<StreakCelebration>` in the app shell — so
 * the 🔥 popup fires the instant the server says the day is earned, on any screen, without the
 * page knowing. Server-authoritative + deduped per day, so it shows exactly once.
 */
interface StreakPopupState {
  open: boolean;
  streak: number;
  /** A live realtime session (the AI Tutor) is on screen → don't slam a full-screen modal over it
   * (it covers the mic controls and breaks the voice turn). The earned streak is held in `pending`
   * and celebrated when the session releases. */
  suppressed: boolean;
  pending: number | null;
  present: (streak: number) => void;
  dismiss: () => void;
  suppress: () => void;
  release: () => void;
}

export const useStreakPopupStore = create<StreakPopupState>((set) => ({
  open: false,
  streak: 0,
  suppressed: false,
  pending: null,
  present: (streak) => set((s) => (s.suppressed ? { pending: streak } : { open: true, streak })),
  dismiss: () => set({ open: false }),
  suppress: () => set({ suppressed: true }),
  release: () =>
    set((s) =>
      s.pending != null
        ? { suppressed: false, pending: null, open: true, streak: s.pending }
        : { suppressed: false },
    ),
}));

import { create } from "zustand";
import { persist } from "zustand/middleware";

import type { RecallHistoryEntry, RecallOutcome } from "@/features/kanji/model/types";

interface RecallHistoryState {
  entries: RecallHistoryEntry[];
  record: (e: Omit<RecallHistoryEntry, "id" | "at">) => void;
  forChar: (char: string) => RecallHistoryEntry[];
}

export const useRecallHistoryStore = create<RecallHistoryState>()(
  persist(
    (set, get) => ({
      entries: [],
      record: (e) =>
        set((s) => ({
          entries: [
            {
              ...e,
              id: crypto.randomUUID(),
              at: new Date().toISOString(),
            },
            ...s.entries,
          ].slice(0, 500),
        })),
      forChar: (char) => get().entries.filter((x) => x.kanji_char === char),
    }),
    { name: "nihonjung-kanji-recall-history" },
  ),
);

export function outcomeLabel(o: RecallOutcome, uiLang: string): string {
  const id = { correct: "Benar", wrong: "Salah", skipped: "Lewati" };
  const en = { correct: "Correct", wrong: "Wrong", skipped: "Skipped" };
  return uiLang === "id" ? id[o] : en[o];
}

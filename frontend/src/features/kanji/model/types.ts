import type { DueCard, FsrsRating } from "@/entities/card/types";

export type RecallOutcome = "correct" | "wrong" | "skipped";
export type ReviewPhase = "recall" | "reveal";

export interface RecallHistoryEntry {
  id: string;
  card_id: string;
  kanji_char: string;
  outcome: RecallOutcome;
  answer_text: string | null;
  at: string;
}

export function masteryTierFromCard(card: DueCard): number {
  const stability = Number(card.fsrs_state.stability ?? 0);
  if (stability <= 0) return 0;
  if (stability < 1) return 1;
  if (stability < 7) return 2;
  if (stability < 21) return 3;
  if (stability < 60) return 4;
  return 5;
}

export const RATING_LABELS: Record<FsrsRating, string> = {
  1: "Again",
  2: "Hard",
  3: "Good",
  4: "Easy",
};

export const RATING_INTERVAL_HINT: Record<FsrsRating, string> = {
  1: "<1m",
  2: "~8m",
  3: "~4d",
  4: "~9d",
};

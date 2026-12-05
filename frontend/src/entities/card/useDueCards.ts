import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  bootstrapKanjiDeck,
  fetchDueCards,
  fetchPersonalizedDueCards,
  submitReview,
} from "@/entities/card/api";
import { KANJI_SESSION_LIMIT } from "@/entities/card/sessionLimit";
import type { ReviewRequest } from "@/entities/card/types";

export const dueCardsKey = ["srs", "due"] as const;

export function useDueCards(limit = KANJI_SESSION_LIMIT, smartOrder = false, enabled = true) {
  return useQuery({
    queryKey: [...dueCardsKey, limit, smartOrder ? "smart" : "fsrs"],
    queryFn: () =>
      smartOrder ? fetchPersonalizedDueCards(limit, "llm") : fetchDueCards(limit),
    enabled,
    // The deck is a *stable session snapshot*, not a live feed. Fetch it once, then keep serving
    // that same ordered set across tab navigation — the review session owns its in-memory queue
    // and position, so re-deriving from a fresh (re-ranked) fetch on every remount is what made
    // the queue reshuffle and the counter jump (2/15 → 1/14). We refetch ONLY on the things that
    // genuinely start a new deck: an explicit `refetch()` (restart / session complete), a
    // bootstrap `invalidateQueries`, or a hard reload (the cache is in-memory, so it's empty
    // then). No auto-refetch on mount / focus / reconnect.
    staleTime: Infinity,
    refetchOnMount: false,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  });
}

export function useBootstrapDeck() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (limit?: number) => bootstrapKanjiDeck(limit),
    onSuccess: () => qc.invalidateQueries({ queryKey: dueCardsKey }),
  });
}

export function useReviewMutation() {
  // Intentionally does NOT invalidate the due query. The review session owns its in-memory
  // queue and refetches only when the deck is cleared (see useReviewSession). Invalidating
  // here would re-hit /srs/due[/personalized] on every rating — and for the personalized
  // deck that means re-running a 5-8s/15k-token LLM call (or, with the server cache, a
  // pointless round-trip that could reshuffle the live queue mid-session). See backend/docs/32.
  return useMutation({
    mutationFn: (body: ReviewRequest) => submitReview(body),
  });
}

import { apiFetch, apiFetchBlob } from "@/shared/api/client";
import type {
  BootstrapResponse,
  DueResponse,
  ReviewRequest,
  ReviewResponse,
} from "@/entities/card/types";

export function fetchDueCards(limit = 15): Promise<DueResponse> {
  return apiFetch<DueResponse>(`/srs/due?limit=${limit}`);
}

/**
 * Recall-history-personalized deck ordering (backend/docs/32). `smart="llm"` asks for LLM
 * refinement; the server degrades to recall-weighted v1 / FSRS on any failure, so this is
 * always safe to call. Same `DueResponse` shape as `/srs/due`.
 */
export function fetchPersonalizedDueCards(
  limit = 15,
  smart: "v1" | "llm" = "llm",
  renew = false,
): Promise<DueResponse> {
  const q = new URLSearchParams({ limit: String(limit), smart });
  if (renew) q.set("renew", "true");
  return apiFetch<DueResponse>(`/srs/due/personalized?${q}`);
}

export function bootstrapKanjiDeck(limit = 15): Promise<BootstrapResponse> {
  return apiFetch<BootstrapResponse>(`/srs/bootstrap?limit=${limit}`, { method: "POST", body: "{}" });
}

export function submitReview(body: ReviewRequest): Promise<ReviewResponse> {
  return apiFetch<ReviewResponse>("/srs/review", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export interface CheckRequest {
  card_id: string;
  answer: string;
  mode?: "production" | "spoken";
}

export interface CheckResponse {
  correct: boolean;
  normalized_answer: string;
  expected: string[];
  primary_reading?: string | null;
}

export function checkProduction(body: CheckRequest): Promise<CheckResponse> {
  return apiFetch<CheckResponse>("/srs/check", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function recallSkip(body: { card_id: string; reviewed_at: string }): Promise<void> {
  return apiFetch<void>("/srs/recall/skip", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function fetchKanjiSpeak(char: string, text: string): Promise<Blob> {
  const q = new URLSearchParams({ text });
  return apiFetchBlob(`/kanji/${encodeURIComponent(char)}/speak?${q}`);
}

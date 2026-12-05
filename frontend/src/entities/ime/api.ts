import { apiFetch } from "@/shared/api/client";
import type { ImeCandidate } from "@/shared/lib/ime";

/** `GET /ime/candidates` — backend/docs/10 §7.2. Library words for the kana just typed. */
export interface ImeCandidatesResponse {
  items: ImeCandidate[];
}

export function fetchImeCandidates(q: string): Promise<ImeCandidatesResponse> {
  return apiFetch<ImeCandidatesResponse>(`/ime/candidates?q=${encodeURIComponent(q)}`);
}

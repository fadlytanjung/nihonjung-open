import type { MeQuota } from "@/lib/authApi";

/** Daily AI token budget exhausted (explain, smart order LLM, tutor, …). */
export function isTokensExhausted(q: MeQuota): boolean {
  if (!q.enabled) return false;
  return q.remaining_tokens <= 0;
}

/** Daily or monthly voice/audio budget exhausted (TTS, speaking, translator). */
export function isAudioExhausted(q: MeQuota): boolean {
  if (!q.enabled) return false;
  return q.remaining_audio_seconds <= 0;
}

/** Genki fraction 0..1 for the top-bar energy meter (tokens remaining). */
export function tokenGenkiFraction(q: MeQuota): number {
  if (!q.enabled || q.daily_token_limit <= 0) return 1;
  return Math.max(0, Math.min(1, q.remaining_tokens / q.daily_token_limit));
}

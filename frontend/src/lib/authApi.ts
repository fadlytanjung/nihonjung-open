import { apiFetch, postJson } from "@/shared/api/client";
import type { AuthUser } from "@/store/authStore";
import { useAuthStore } from "@/store/authStore";

export interface LoginResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
  user: AuthUser;
}

export interface UsageBreakdownItem {
  operation: string;
  tokens: number;
  audio_seconds: number;
}

export interface MeQuota {
  enabled: boolean;
  daily_audio_limit_seconds: number;
  daily_token_limit: number;
  audio_seconds_used_today: number;
  tokens_used_today: number;
  monthly_audio_limit_seconds: number;
  audio_seconds_used_month: number;
  remaining_tokens: number;
  remaining_audio_seconds: number;
  breakdown: UsageBreakdownItem[];
}

export interface MeResponse {
  id: string;
  email: string;
  display_name: string | null;
  role: string;
  ui_lang: string;
  timezone?: string | null; // IANA, captured from the browser
  photo_url?: string | null; // freshly GCS-signed each call
  // First-run UI state, server-side (per-page intro banners now, tour later). A truthy key means
  // the user dismissed/completed that step → the client hides it. Absent/false = show it.
  onboarding?: Record<string, unknown>;
  /** Cross-device learner prefs (`kanji_smart_order`, …). */
  preferences?: Record<string, unknown>;
  quota: MeQuota;
  /** Which tutor engine the next session runs on (spec 004c). The server decides again at open. */
  tutor_engine?: "classic" | "live";
  tutor_session_secs?: number;
  /** Spec 005: exam practice is visible only when true (admins always). */
  exam_access?: boolean;
}

export interface ProfileUpdate {
  display_name?: string;
  ui_lang?: string;
  timezone?: string; // IANA, e.g. Asia/Tokyo
}

/** PATCH /me — persists profile prefs (UI language, timezone) to the database. */
export function updateProfile(body: ProfileUpdate): Promise<MeResponse> {
  return apiFetch<MeResponse>("/me", { method: "PATCH", body: JSON.stringify(body) });
}

/** PATCH /me/onboarding — mark first-run UI step(s) seen/done (e.g. dismiss an intro banner) so
 *  they never reappear on any device. Shallow-merged server-side; returns the fresh /me. */
export function markOnboarding(steps: Record<string, unknown>): Promise<MeResponse> {
  return apiFetch<MeResponse>("/me/onboarding", {
    method: "PATCH",
    body: JSON.stringify({ steps }),
  });
}

/** PATCH /me/preferences — persist cross-device prefs (kanji smart order, …). */
export function patchPreferences(prefs: Record<string, unknown>): Promise<MeResponse> {
  return apiFetch<MeResponse>("/me/preferences", {
    method: "PATCH",
    body: JSON.stringify({ prefs }),
  });
}

/** FE redirect flow: hand the Google auth code to the backend for exchange. */
export function exchangeGoogleCode(code: string, redirectUri: string): Promise<LoginResponse> {
  return postJson<LoginResponse>("/auth/google/exchange", { code, redirect_uri: redirectUri });
}

export function fetchMe(): Promise<MeResponse> {
  return apiFetch<MeResponse>("/me");
}

export async function logout(): Promise<void> {
  const { refreshToken, clear } = useAuthStore.getState();
  if (refreshToken) {
    await postJson("/auth/logout", { refresh_token: refreshToken }).catch(() => {});
  }
  clear();
}

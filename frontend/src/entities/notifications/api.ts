import { apiFetch } from "@/shared/api/client";

/** Mark a notification read so it stops coming back in the WS connect catch-up. */
export function markNotificationRead(id: string): Promise<void> {
  return apiFetch<void>(`/notifications/${encodeURIComponent(id)}/read`, { method: "POST" });
}

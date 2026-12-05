import { useEffect, useRef } from "react";
import { useQueryClient } from "@tanstack/react-query";

import type { SourceAdmin } from "@/entities/admin/types";
import { markNotificationRead } from "@/entities/notifications/api";
import { useStreakPopupStore } from "@/entities/notifications/streakPopupStore";
import { meQueryKey } from "@/entities/user/useMe";
import {
  openNotificationsStream,
  type NotificationWire,
} from "@/shared/api/notificationsWs";
import { useAuthStore } from "@/store/authStore";

/**
 * Subscribe to the realtime notification stream (learner `AppShell` + `AdminShell`).
 *
 * - `user.preferences_changed` — server-authoritative `ui_lang` across devices.
 * - `streak.earned` — celebration popup.
 * - `admin.source.status_changed` — invalidate admin ingest queries (no polling).
 */
export const adminSourceQueryKeys = (sourceId: string) => [
  ["admin", "source", sourceId] as const,
  ["admin", "uploads"] as const,
  ["admin", "sources"] as const,
];

const ADMIN_LIST_INVALIDATE_MS = 1500;

export function useNotificationStream() {
  const qc = useQueryClient();
  const listInvalidateTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    const scheduleAdminListRefresh = () => {
      if (listInvalidateTimer.current) return;
      listInvalidateTimer.current = setTimeout(() => {
        listInvalidateTimer.current = null;
        void qc.invalidateQueries({ queryKey: ["admin", "uploads"] });
        void qc.invalidateQueries({ queryKey: ["admin", "sources"] });
      }, ADMIN_LIST_INVALIDATE_MS);
    };
    const applyPreferences = (n: NotificationWire) => {
      const nextLang = n.data?.ui_lang;
      if (nextLang === "id" || nextLang === "en") {
        const user = useAuthStore.getState().user;
        if (user && user.ui_lang !== nextLang) {
          useAuthStore.getState().setUser({ ...user, ui_lang: nextLang });
        }
        void qc.invalidateQueries({ queryKey: meQueryKey });
      }
      // Sync events are one-shot — mark read so the next connect's catch-up doesn't replay it.
      void markNotificationRead(n.notification_id).catch(() => {});
    };

    const applyStreakEarned = (n: NotificationWire) => {
      const streak = typeof n.data?.streak === "number" ? n.data.streak : 0;
      useStreakPopupStore.getState().present(streak);
      // One-shot: mark read so a reconnect's catch-up doesn't re-pop the same day's celebration.
      void markNotificationRead(n.notification_id).catch(() => {});
    };

    const applyAdminSourceStatus = (n: NotificationWire) => {
      const sid = n.data?.source_id;
      if (typeof sid === "string") {
        const status = typeof n.data?.status === "string" ? n.data.status : undefined;
        const chunkCount =
          typeof n.data?.chunk_count === "number" ? n.data.chunk_count : undefined;
        qc.setQueryData<SourceAdmin>(["admin", "source", sid], (old) => {
          if (!old) return old;
          return {
            ...old,
            ...(status != null ? { status } : {}),
            ...(chunkCount != null ? { chunk_count: chunkCount } : {}),
          };
        });
        if (!qc.getQueryData<SourceAdmin>(["admin", "source", sid])) {
          void qc.invalidateQueries({ queryKey: ["admin", "source", sid] });
        }
        scheduleAdminListRefresh();
      }
      void markNotificationRead(n.notification_id).catch(() => {});
    };

    const handle = (n: NotificationWire) => {
      if (n.type === "user.preferences_changed") applyPreferences(n);
      else if (n.type === "streak.earned") applyStreakEarned(n);
      else if (n.type === "admin.source.status_changed") applyAdminSourceStatus(n);
    };

    const stream = openNotificationsStream({
      onConnected: (unread) => unread.forEach(handle),
      onNotification: handle,
    });
    return () => {
      if (listInvalidateTimer.current) clearTimeout(listInvalidateTimer.current);
      stream.close();
    };
  }, [qc]);
}

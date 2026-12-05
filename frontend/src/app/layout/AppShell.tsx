import { useEffect, useRef } from "react";
import { Outlet } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";

import { TabBar } from "@/app/layout/TabBar";
import { TopBar } from "@/app/layout/TopBar";
import { useStreakPopupStore } from "@/entities/notifications/streakPopupStore";
import { useNotificationStream } from "@/entities/notifications/useNotificationStream";
import { meQueryKey, useMe } from "@/entities/user/useMe";
import { updateProfile } from "@/lib/authApi";
import { t, useLang } from "@/shared/i18n";
import { StreakCelebration } from "@/shared/ui/StreakCelebration";
import { useAuthStore } from "@/store/authStore";

/** Mobile-first phone column; centered on desktop with grey gutters. */
export function AppShell() {
  // Prefetch `/me` so genki meters + quota gates are ready on every tab.
  const { data: me } = useMe();
  const qc = useQueryClient();
  const tzSent = useRef(false);
  const lang = useLang();
  const user = useAuthStore((s) => s.user);
  const setUser = useAuthStore((s) => s.setUser);
  // Realtime stream: server-authoritative language sync + the 🔥 streak popup (server emits
  // `streak.earned` the moment a kanji round / translator threshold is met, deduped per day).
  useNotificationStream();
  const streak = useStreakPopupStore();

  // Language is SERVER-authoritative: reconcile the server's `ui_lang` from `/me` into the auth
  // store whenever it differs (login on a new device, a change made elsewhere while we were
  // offline, or focus-refetch). The live WS handles the instant cross-device case; this covers
  // every fetch. `useLang` reads the store, so the whole UI re-renders on change.
  useEffect(() => {
    if (!me || !user) return;
    if (me.ui_lang && me.ui_lang !== user.ui_lang) setUser({ ...user, ui_lang: me.ui_lang });
  }, [me, user, setUser]);

  // Capture the browser's IANA timezone once when the account has none yet, so streak/quota
  // day-boundaries key on the learner's real local midnight (server falls back to the default).
  useEffect(() => {
    if (!me || me.timezone || tzSent.current) return;
    const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
    if (!tz) return;
    tzSent.current = true;
    void updateProfile({ timezone: tz }).then(() =>
      qc.invalidateQueries({ queryKey: meQueryKey }),
    );
  }, [me, qc]);

  return (
    <div className="flex min-h-dvh justify-center bg-bg-app">
      <div
        className="relative flex w-full max-w-[var(--app-max-width)] h-dvh flex-col overflow-hidden
                   bg-surface sm:my-4 sm:h-[calc(100dvh-2rem)]
                   sm:rounded-[var(--radius-xl)] sm:shadow-[var(--shadow-card)]"
      >
        <TopBar />
        <main className="flex-1 overflow-y-auto px-4 pb-[calc(env(safe-area-inset-bottom)+72px)]">
          <Outlet />
        </main>
        <TabBar />
      </div>
      <StreakCelebration
        open={streak.open}
        streak={streak.streak}
        daysLabel={t(lang, "streak.celebrate.days")}
        title={t(lang, streak.streak <= 1 ? "streak.celebrate.titleNew" : "streak.celebrate.title")}
        subtitle={t(lang, "streak.celebrate.subtitle")}
        cta={t(lang, "streak.celebrate.cta")}
        onClose={streak.dismiss}
      />
    </div>
  );
}

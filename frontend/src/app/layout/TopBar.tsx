import { Flame, Zap } from "lucide-react";
import { Link } from "react-router-dom";

import { LangToggle } from "@/app/layout/LangToggle";
import { useDashboard } from "@/entities/dashboard/useDashboard";
import { useQuota } from "@/entities/user/useMe";
import { useAuthStore } from "@/store/authStore";
import { Avatar } from "@/shared/ui/Avatar";
import { Skeleton } from "@/shared/ui/Skeleton";
import { cn } from "@/shared/lib/cn";

/** Streak · genki · lang · profile — genki from `/me` token remaining. */
export function TopBar() {
  const user = useAuthStore((s) => s.user);
  const { quota, tokenGenki, tokensExhausted, isLoading, photoUrl, refreshPhoto } = useQuota();
  const { data: dash, isLoading: dashLoading } = useDashboard();
  // Cold start (Cloud Run scale-to-zero): meters have no data yet → skeleton, not 0 / "—".
  const metersLoading = (isLoading && !quota) || (dashLoading && !dash);

  const genkiPct = Math.round(tokenGenki * 100);
  const genkiLabel = tokensExhausted ? "0%" : `${genkiPct}%`;

  const streak = dash?.streak ?? 0;
  const streakState = dash?.streak_state ?? "broken";
  const flameColor =
    streakState === "active" ? "text-[#FF9D00]" :
    streakState === "at_risk" ? "text-warning" :
    "text-text-muted";

  return (
    <header
      className="sticky top-0 z-10 flex items-center justify-between gap-2
                 border-b border-border bg-surface/95 px-4 py-3 backdrop-blur-sm"
    >
      <div className="flex items-center gap-3 text-sm font-semibold">
        {metersLoading ? (
          <>
            <Skeleton className="h-5 w-12 rounded-full" />
            <Skeleton className="h-5 w-12 rounded-full" />
          </>
        ) : (
          <>
            <span
              className={cn("inline-flex items-center gap-1", flameColor)}
              aria-label={`Streak: ${streak} days`}
            >
              <Flame className="size-4" aria-hidden />
              <span>{streak}</span>
            </span>
            <span
              className={cn(
                "inline-flex items-center gap-1",
                tokensExhausted ? "text-error" : "text-voice",
              )}
              aria-label="Genki energy"
              title={
                quota
                  ? `${quota.remaining_tokens.toLocaleString()} / ${quota.daily_token_limit.toLocaleString()} tokens`
                  : undefined
              }
            >
              <Zap className="size-4" aria-hidden />
              <span className={tokensExhausted ? "font-bold" : "text-text-muted"}>{genkiLabel}</span>
            </span>
          </>
        )}
      </div>

      <div className="flex items-center gap-2">
        <LangToggle />
        <Link
          to="/"
          className="rounded-full focus-visible:outline-2 focus-visible:outline-brand"
          aria-label="Profile"
        >
          <Avatar src={photoUrl} name={user?.display_name ?? user?.email} size={32} onPhotoError={refreshPhoto} />
        </Link>
      </div>
    </header>
  );
}

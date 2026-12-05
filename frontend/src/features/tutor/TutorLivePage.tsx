import { Clock, Lightbulb, Mic, MicOff } from "lucide-react";
import { useEffect, useState } from "react";

import { useStreakPopupStore } from "@/entities/notifications/streakPopupStore";
import { useQuota } from "@/entities/user/useMe";
import { LatestTurn } from "@/features/tutor/components/LatestTurn";
import { RecapSheet } from "@/features/tutor/components/RecapSheet";
import { TutorEntry } from "@/features/tutor/components/TutorEntry";
import { useTutorLiveSession } from "@/features/tutor/hooks/useTutorLiveSession";
import type { Scenario } from "@/features/tutor/model/types";
import { t, type StringKey, useLang } from "@/shared/i18n";
import { cn } from "@/shared/lib/cn";
import { Button } from "@/shared/ui/Button";
import { Button3D } from "@/shared/ui/Button3D";
import { QuotaBlockedCard } from "@/shared/ui/QuotaBlockedCard";

const TURN_KEY: Record<string, StringKey> = {
  listening: "tutor.live.listening",
  learner_speaking: "tutor.live.youSpeaking",
  pausing: "tutor.takeYourTime",
  thinking: "tutor.status.thinking",
  speaking: "tutor.live.speaking",
  check_in: "tutor.live.speaking",
};

function fmt(s: number): string {
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

/**
 * The live tutor (spec 004c): no tap-to-talk — the mic is open, the learner just talks, and can
 * talk over the tutor. Shown only to learners an admin has activated; everyone else gets the
 * classic page. Reuses the single-turn stage, the chips and the recap of the classic tutor.
 */
export function TutorLivePage({ scenarios, onUseClassic }: { scenarios: Scenario[]; onUseClassic: () => void }) {
  const uiLang = useLang();
  const { audioExhausted } = useQuota();
  const session = useTutorLiveSession(uiLang);
  const [recapOpen, setRecapOpen] = useState(true);

  // Hold the full-screen streak celebration until the call is over (it would cover the session).
  const inCall = session.status !== "idle";
  useEffect(() => {
    const store = useStreakPopupStore.getState();
    if (!inCall) {
      store.release();
      return;
    }
    store.suppress();
    return () => store.release();
  }, [inCall]);

  if (audioExhausted || session.status === "blocked") {
    return (
      <div className="py-8">
        <QuotaBlockedCard kind="audio" />
      </div>
    );
  }

  if (session.status === "idle") {
    return (
      <TutorEntry
        uiLang={uiLang}
        scenarios={scenarios}
        onStart={(c) => {
          setRecapOpen(true);
          void session.start(c);
        }}
      />
    );
  }

  if (session.status === "error") {
    const unavailable = session.error === "live_unavailable" || session.error === "unsupported";
    return (
      <div className="flex h-full flex-col items-center justify-center gap-3 px-6 text-center" role="alert">
        <p className="text-base text-text-muted">
          {t(
            uiLang,
            session.error === "not-allowed"
              ? "tutor.micBlocked"
              : unavailable
                ? "tutor.live.unavailable"
                : "tutor.errorGeneric",
          )}
        </p>
        <div className="flex gap-2">
          <Button variant="ghost" onClick={session.reset}>
            {t(uiLang, "common.retry")}
          </Button>
          {unavailable && <Button onClick={onUseClassic}>{t(uiLang, "tutor.live.useClassic")}</Button>}
        </div>
      </div>
    );
  }

  let lastTutorTurn = null as (typeof session.turns)[number] | null;
  for (let i = session.turns.length - 1; i >= 0; i--) {
    if (session.turns[i].role === "tutor") {
      lastTutorTurn = session.turns[i];
      break;
    }
  }
  const connecting = session.status === "connecting";
  const learnerTalking = session.turn === "learner_speaking" || session.turn === "pausing";
  const tutorTalking = session.turn === "speaking" || session.turn === "check_in";
  const label = connecting
    ? t(uiLang, "tutor.status.connecting")
    : session.muted
      ? t(uiLang, "tutor.live.muted")
      : t(uiLang, TURN_KEY[session.turn] ?? "tutor.live.listening");

  return (
    <div className="flex h-full flex-col">
      <header className="flex shrink-0 items-center justify-between gap-2 pb-2 pt-3">
        <span
          className={cn(
            "inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-sm font-bold tabular-nums",
            session.remainingSecs <= 30
              ? "bg-amber-500/15 text-amber-600 dark:text-amber-400"
              : "bg-primary/10 text-primary",
          )}
          aria-label={t(uiLang, "tutor.timeLeft", { t: fmt(session.remainingSecs) })}
        >
          <Clock className="size-4" aria-hidden />
          {fmt(session.remainingSecs)}
        </span>
        <div className="flex items-center gap-2">
          {session.remaining != null && (
            <span className="rounded-full bg-surface-2 px-2.5 py-1 text-xs font-bold tabular-nums text-text-muted">
              {t(uiLang, "tutor.left", { t: fmt(session.remaining) })}
            </span>
          )}
          <Button variant="ghost" onClick={session.end}>
            {t(uiLang, "tutor.end")}
          </Button>
        </div>
      </header>

      <LatestTurn
        live={session.live}
        tutorTurn={lastTutorTurn}
        scaffold={session.scaffold}
        correction={session.correction}
        emptyHint={t(uiLang, "tutor.takeYourTime")}
        tutorLabel={t(uiLang, "tutor.tutor")}
        wantLabel={(phrase) => t(uiLang, "tutor.want", { phrase })}
      />

      {/* Open-mic dock: what you said, what is happening, mute, and a way to ask for help */}
      <div className="shrink-0 space-y-3 pb-3 pt-2">
        <p className="min-h-5 truncate px-4 text-center text-sm text-text-muted" lang="ja" aria-live="polite">
          {session.partial}
        </p>
        <div className="flex items-center justify-center gap-3" role="status" aria-live="polite">
          <span
            aria-hidden
            className={cn(
              "size-3 rounded-full transition-colors motion-safe:transition-transform",
              session.muted
                ? "bg-text-muted"
                : learnerTalking
                  ? "scale-125 bg-success"
                  : tutorTalking
                    ? "bg-voice motion-safe:animate-pulse"
                    : "bg-primary",
            )}
          />
          <span className="text-sm font-bold text-text">{label}</span>
        </div>
        <div className="flex items-center justify-center gap-3">
          <button
            type="button"
            onClick={session.toggleMute}
            disabled={connecting}
            aria-pressed={session.muted}
            aria-label={t(uiLang, session.muted ? "tutor.live.unmute" : "tutor.live.mute")}
            className={cn(
              "grid size-14 place-items-center rounded-full border-2 transition-colors disabled:opacity-50",
              "focus-visible:outline-2 focus-visible:outline-brand",
              session.muted
                ? "border-error/50 bg-error/10 text-error"
                : "border-primary/40 bg-primary/10 text-primary",
            )}
          >
            {session.muted ? <MicOff className="size-6" aria-hidden /> : <Mic className="size-6" aria-hidden />}
          </button>
          <button
            type="button"
            onClick={session.requestHint}
            disabled={connecting || tutorTalking}
            className="flex items-center gap-1.5 rounded-2xl border border-border bg-surface px-4 py-2 text-sm text-text-muted
                       hover:border-primary disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-brand"
          >
            <Lightbulb className="size-4" aria-hidden />
            {t(uiLang, "tutor.dontKnow")} <span className="font-bold text-text">{t(uiLang, "tutor.tapHere")}</span>
          </button>
        </div>
        <p className="px-4 text-center text-xs text-text-muted">{t(uiLang, "tutor.live.justTalk")}</p>
      </div>

      {session.recap && (
        <RecapSheet
          recap={session.recap}
          open={recapOpen}
          onClose={() => {
            setRecapOpen(false);
            session.reset();
          }}
          title={t(uiLang, "tutor.recap.title")}
          minutesLabel={t(uiLang, "tutor.recap.minutes", { n: session.recap.minutes })}
          winsLabel={t(uiLang, "tutor.recap.wins")}
          improveLabel={t(uiLang, "tutor.recap.improve")}
          tipLabel={t(uiLang, "tutor.recap.tip")}
          fixesLabel={t(uiLang, "tutor.recap.fixes")}
          doneLabel={t(uiLang, "tutor.recap.done")}
        />
      )}

      {session.quotaExceeded && !session.recap && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-6 backdrop-blur-sm" role="dialog" aria-modal="true">
          <div className="w-full max-w-xs rounded-3xl border border-border bg-surface p-6 text-center shadow-card">
            <p className="text-4xl" aria-hidden>⏳</p>
            <h2 className="mt-2 font-display text-xl font-extrabold text-text">{t(uiLang, "tutor.quota.title")}</h2>
            <p className="mt-2 text-sm text-text-muted">
              {t(uiLang, session.quotaExceeded === "tokens" ? "tutor.quota.tokensBody" : "tutor.quota.audioBody")}
            </p>
            <Button3D variant="primary" className="mt-5 w-full" onClick={session.end}>
              {t(uiLang, "tutor.quota.end")}
            </Button3D>
          </div>
        </div>
      )}
    </div>
  );
}

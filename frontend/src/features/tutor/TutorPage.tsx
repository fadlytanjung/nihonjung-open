import { Clock, Lightbulb } from "lucide-react";
import { useEffect, useState } from "react";

import { useStreakPopupStore } from "@/entities/notifications/streakPopupStore";
import { useQuota } from "@/entities/user/useMe";
import { t, type StringKey, useLang } from "@/shared/i18n";
import { Button } from "@/shared/ui/Button";
import { Button3D } from "@/shared/ui/Button3D";
import { QuotaBlockedCard } from "@/shared/ui/QuotaBlockedCard";
import { PaceToast } from "@/features/tutor/components/Chips";
import { LatestTurn } from "@/features/tutor/components/LatestTurn";
import { MicButton } from "@/features/tutor/components/MicButton";
import { RecapSheet } from "@/features/tutor/components/RecapSheet";
import { TutorEntry } from "@/features/tutor/components/TutorEntry";
import { TutorLivePage } from "@/features/tutor/TutorLivePage";
import { useTutorSession } from "@/features/tutor/hooks/useTutorSession";
import type { Scenario, TutorStatus } from "@/features/tutor/model/types";

// Roleplay options (mirror backend GET /tutor/scenarios). Free talk needs no entry here.
const SCENARIOS: Scenario[] = [
  { id: "jibun_shoukai", title_id: "Perkenalan diri", title_en: "Self-introduction", lesson: null },
  { id: "combini", title_id: "Di konbini", title_en: "At the convenience store", lesson: null },
  { id: "restaurant", title_id: "Di restoran", title_en: "At a restaurant", lesson: null },
  { id: "directions", title_id: "Menanyakan arah", title_en: "Asking for directions", lesson: null },
  { id: "hobbies", title_id: "Hobi & kesukaan", title_en: "Hobbies & favorites", lesson: null },
];

const STATUS_KEY: Partial<Record<TutorStatus, StringKey>> = {
  connecting: "tutor.status.connecting",
  listening: "tutor.status.listening",
  thinking: "tutor.status.thinking",
  speaking: "tutor.status.speaking",
};

function fmtRemaining(s: number): string {
  const m = Math.floor(s / 60);
  return `${m}:${String(s % 60).padStart(2, "0")}`;
}

/**
 * Picks the tutor engine (spec 004c). `/me` says which engine this learner's sessions run on; an
 * admin activates the live engine per user. If the live engine cannot start, the learner can
 * carry on with the classic one.
 */
export function TutorPage() {
  const { me } = useQuota();
  const [useClassic, setUseClassic] = useState(false);
  if (me?.tutor_engine === "live" && !useClassic) {
    return <TutorLivePage scenarios={SCENARIOS} onUseClassic={() => setUseClassic(true)} />;
  }
  return <TutorClassicPage engine={useClassic ? "classic" : undefined} />;
}

/** The tap-to-talk tutor (backend docs 47/48): the default engine for everyone not activated. */
function TutorClassicPage({ engine }: { engine?: "classic" }) {
  const uiLang = useLang();
  const { audioExhausted } = useQuota();
  const session = useTutorSession(uiLang, engine);
  const [recapOpen, setRecapOpen] = useState(true);

  // Hold the full-screen 🔥 streak celebration while a session is live — it covers the mic controls
  // and breaks the voice turn (it fires at ~30s, mid-conversation). It's celebrated when we go back
  // to idle (after the recap), so the reward still lands without hijacking the call.
  const sessionLive = session.status !== "idle";
  useEffect(() => {
    const store = useStreakPopupStore.getState();
    if (!sessionLive) {
      store.release();
      return;
    }
    store.suppress();
    return () => store.release(); // session ended OR navigated away → celebrate (or just un-suppress)
  }, [sessionLive]);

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
        scenarios={SCENARIOS}
        onStart={(c) => {
          setRecapOpen(true);
          void session.start(c);
        }}
      />
    );
  }

  const micDisabled = !(session.status === "listening" || session.recording);
  // Single-turn stage shows only the most recent tutor line (history lives in the recap + transcript).
  let lastTutorTurn = null as (typeof session.turns)[number] | null;
  for (let i = session.turns.length - 1; i >= 0; i--) {
    if (session.turns[i].role === "tutor") {
      lastTutorTurn = session.turns[i];
      break;
    }
  }

  return (
    <div className="flex h-full flex-col">
      <header className="flex shrink-0 items-center justify-between gap-2 pb-2 pt-3">
        {/* 3-min session countdown (server-enforced) — turns amber in the last 30s */}
        <span
          className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-sm font-bold tabular-nums ${
            session.remainingSecs <= 30
              ? "bg-amber-500/15 text-amber-600 dark:text-amber-400"
              : "bg-primary/10 text-primary"
          }`}
          aria-label={t(uiLang, "tutor.timeLeft", { t: fmtRemaining(session.remainingSecs) })}
        >
          <Clock className="size-4" aria-hidden />
          {fmtRemaining(session.remainingSecs)}
        </span>
        <div className="flex items-center gap-2">
          {session.remaining != null && (
            <span className="rounded-full bg-surface-2 px-2.5 py-1 text-xs font-bold tabular-nums text-text-muted">
              {t(uiLang, "tutor.left", { t: fmtRemaining(session.remaining) })}
            </span>
          )}
          <Button variant="ghost" onClick={session.end}>
            {t(uiLang, "tutor.end")}
          </Button>
        </div>
      </header>

      {session.pace && (
        <div className="shrink-0 px-2 pt-2">
          <PaceToast
            key={session.pace.n}
            pace={session.pace.dir}
            slowerLabel={t(uiLang, "tutor.pace.slower")}
            fasterLabel={t(uiLang, "tutor.pace.faster")}
          />
        </div>
      )}

      {/* Single-turn stage: only the latest tutor line + helpers + correction/scaffold (no scroll) */}
      <LatestTurn
        live={session.live}
        tutorTurn={lastTutorTurn}
        scaffold={session.scaffold}
        correction={session.correction}
        emptyHint={t(uiLang, "tutor.takeYourTime")}
        tutorLabel={t(uiLang, "tutor.tutor")}
        wantLabel={(phrase) => t(uiLang, "tutor.want", { phrase })}
      />

      {/* Tap-to-talk dock */}
      <div className="shrink-0 space-y-2 pb-3 pt-2">
        {session.status === "error" ? (
          <div className="flex flex-col items-center gap-2" role="alert">
            <p className="text-center text-sm text-text-muted">
              {t(uiLang, session.error === "not-allowed" ? "tutor.micBlocked" : "tutor.errorGeneric")}
            </p>
            <Button variant="ghost" onClick={session.reset}>
              {t(uiLang, "common.retry")}
            </Button>
          </div>
        ) : (
          <>
            {/* live transcript only while recording (no always-on listening UI) */}
            {session.recording && session.partial && (
              <p className="truncate px-4 text-center text-sm text-text-muted" lang="ja">
                {session.partial}…
              </p>
            )}
            <p className="px-4 text-center text-sm font-bold text-text">
              {session.recording
                ? t(uiLang, "tutor.speakOutLoud")
                : session.status === "thinking" || session.status === "speaking"
                  ? t(uiLang, STATUS_KEY[session.status] ?? "tutor.status.thinking")
                  : t(uiLang, "tutor.answerPrompt")}
            </p>
            {session.recording && (
              <p className="text-center text-xs text-text-muted">{t(uiLang, "tutor.tapToStop")}</p>
            )}
            <div className="flex justify-center">
              <MicButton
                recording={session.recording}
                disabled={micDisabled}
                onToggle={session.toggleRecording}
                speakLabel={t(uiLang, "tutor.tapToSpeak")}
                stopLabel={t(uiLang, "tutor.tapToStop")}
              />
            </div>
            <button
              type="button"
              onClick={session.requestHint}
              disabled={session.status !== "listening"}
              className="mx-auto flex items-center gap-1.5 rounded-2xl border border-border bg-surface px-4 py-2 text-sm text-text-muted
                         hover:border-primary disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-brand"
            >
              <Lightbulb className="size-4" aria-hidden />
              {t(uiLang, "tutor.dontKnow")} <span className="font-bold text-text">{t(uiLang, "tutor.tapHere")}</span>
            </button>
          </>
        )}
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

      {/* Daily cap hit mid-session (voice time OR usage) → one-button end. Hidden once the recap
          replaces the screen. The mic is already disabled server-side. */}
      {session.quotaExceeded && !session.recap && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-6 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
        >
          <div className="w-full max-w-xs rounded-3xl border border-border bg-surface p-6 text-center shadow-card">
            <p className="text-4xl" aria-hidden>⏳</p>
            <h2 className="mt-2 font-display text-xl font-extrabold text-text">
              {t(uiLang, "tutor.quota.title")}
            </h2>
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

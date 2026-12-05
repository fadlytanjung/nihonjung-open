import { PenLine, Sparkles } from "lucide-react";
import { AnimatePresence } from "motion/react";
import { useCallback } from "react";

import { useQuota } from "@/entities/user/useMe";
import { useOnboardingStep } from "@/entities/user/useOnboarding";
import { KanjiCardSkeleton } from "@/features/kanji/components/KanjiCardSkeleton";
import { KanjiSessionEnd } from "@/features/kanji/components/KanjiSessionEnd";
import { RecallPanel } from "@/features/kanji/components/RecallPanel";
import { RevealPanel } from "@/features/kanji/components/RevealPanel";
import { KanjiStudyModal } from "@/features/kanji/components/KanjiStudyModal";
import { useReviewSession } from "@/features/kanji/hooks/useReviewSession";
import { useKanjiSmartOrder } from "@/entities/user/useKanjiSmartOrder";
import { t, type Lang } from "@/shared/i18n";
import { Button } from "@/shared/ui/Button";
import { Card } from "@/shared/ui/Card";
import { PageIntro } from "@/shared/ui/PageIntro";
import { QuotaBanner } from "@/shared/ui/QuotaBlockedCard";
import { cn } from "@/shared/lib/cn";
import { useAuthStore } from "@/store/authStore";

export function KanjiReviewPage() {
  const uiLang = (useAuthStore((s) => s.user?.ui_lang) ?? "en") as Lang;
  const { tokensExhausted, audioExhausted } = useQuota();
  const { smartOrder, toggleSmartOrder, saving } = useKanjiSmartOrder();
  const session = useReviewSession();
  const closeStudy = useCallback(() => session.setStudyOpen(false), [session.setStudyOpen]);
  const kanjiIntro = useOnboardingStep("kanji");

  if (session.isLoading) {
    return <KanjiCardSkeleton />;
  }

  if (session.error) {
    return (
      <Card padding="lg" className="my-6 text-center">
        <p className="text-error">{t(uiLang, "kanji.loadError", { err: String(session.error) })}</p>
        <Button className="mt-4" onClick={() => session.restart()}>
          {t(uiLang, "common.retry")}
        </Button>
      </Card>
    );
  }

  if (session.done || !session.current) {
    return (
      <KanjiSessionEnd
        uiLang={uiLang}
        completedCount={session.completedCount}
        totalDue={session.totalDue}
        deckSize={session.deckSize}
        onRestart={() => session.restart()}
      />
    );
  }

  const { current } = session;

  return (
    <div className="flex flex-col gap-4 py-4">
      {kanjiIntro.show && (
        <PageIntro
          icon={<PenLine className="size-5" aria-hidden />}
          title={t(uiLang, "intro.kanji.title")}
          description={t(uiLang, "intro.kanji.desc")}
          onClose={kanjiIntro.dismiss}
        />
      )}
      {(tokensExhausted || audioExhausted) && (
        <QuotaBanner kind={tokensExhausted ? "tokens" : "audio"} />
      )}
      <header className="flex items-center justify-between gap-2">
        <div className="min-w-0">
          <h1 className="font-display text-lg font-extrabold text-text">{t(uiLang, "kanji.title")}</h1>
          <span className="text-sm font-semibold text-text-muted">
            {t(uiLang, "kanji.sessionProgress", {
              left: session.remainingInSession,
              total: session.total,
            })}
          </span>
        </div>
        <button
          type="button"
          aria-pressed={smartOrder && !tokensExhausted}
          disabled={tokensExhausted || saving}
          onClick={toggleSmartOrder}
          title={
            tokensExhausted
              ? t(uiLang, "quota.smartOrderOff")
              : t(uiLang, "kanji.smartOrderHint")
          }
          className={cn(
            "shrink-0 rounded-full border px-3 py-1.5 text-xs font-bold transition-colors",
            tokensExhausted && "cursor-not-allowed opacity-40",
            smartOrder && !tokensExhausted
              ? "border-primary bg-primary/10 text-primary"
              : "border-border bg-surface-2 text-text-muted",
          )}
        >
          <Sparkles className="mr-1 inline size-3.5" aria-hidden />
          {t(uiLang, "kanji.smartOrder")}
        </button>
      </header>

      <AnimatePresence mode="wait" initial={false}>
        {session.phase === "recall" ? (
          <RecallPanel
            key="recall"
            card={current}
            index={session.index}
            total={session.total}
            answer={session.answer}
            onAnswerChange={session.setAnswer}
            onCheck={(reading) => void session.check(reading)}
            onVoiceResult={(transcript) => void session.submitVoice(transcript)}
            onSkip={() => void session.skip()}
            checking={session.checking}
            voiceHint={session.voiceHint}
          />
        ) : (
          session.outcome && (
            <RevealPanel
              key="reveal"
              card={current}
              index={session.index}
              total={session.total}
              uiLang={uiLang}
              outcome={session.outcome}
              onRate={(r) => void session.rate(r)}
              onOpenStudy={() => session.setStudyOpen(true)}
              ratingDisabled={session.ratingPending}
              submitting={session.ratingPending}
              submitTone={session.feedback}
            />
          )
        )}
      </AnimatePresence>

      <KanjiStudyModal
        open={session.studyOpen}
        onClose={closeStudy}
        card={current}
        uiLang={uiLang}
        tokensExhausted={tokensExhausted}
        audioExhausted={audioExhausted}
      />
    </div>
  );
}

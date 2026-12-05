import { Clock, Languages, Plus } from "lucide-react";
import { useEffect } from "react";
import { useSearchParams } from "react-router-dom";

import { ChatTranscript } from "@/features/translator/components/ChatTranscript";
import { TalkDock } from "@/features/translator/components/TalkDock";
import { useTranslatorSession } from "@/features/translator/hooks/useTranslatorSession";
import { useQuota } from "@/entities/user/useMe";
import { useOnboardingStep } from "@/entities/user/useOnboarding";
import { t, useLang } from "@/shared/i18n";
import { Button } from "@/shared/ui/Button";
import { PageIntro } from "@/shared/ui/PageIntro";
import { QuotaBlockedCard } from "@/shared/ui/QuotaBlockedCard";

/** Remaining audio as m:ss (e.g. 182 → "3:02"). */
function fmtRemaining(s: number): string {
  const m = Math.floor(s / 60);
  return `${m}:${String(s % 60).padStart(2, "0")}`;
}

export function TranslatorPage() {
  const uiLang = useLang();
  const { audioExhausted } = useQuota();
  const [params, setParams] = useSearchParams();
  const threadId = params.get("t") ?? undefined;
  const session = useTranslatorSession(uiLang, true, threadId);
  const translatorIntro = useOnboardingStep("translator");

  // Once a conversation has an id, keep it in the URL so a reload / revisit replays the history.
  useEffect(() => {
    if (session.sessionId && session.sessionId !== params.get("t")) {
      const next = new URLSearchParams(params);
      next.set("t", session.sessionId);
      setParams(next, { replace: true });
    }
  }, [session.sessionId, params, setParams]);

  // "New conversation": drop the thread + its URL param so the next tap-to-talk mints a fresh one.
  const startNew = () => {
    session.newConversation();
    const next = new URLSearchParams(params);
    next.delete("t");
    setParams(next, { replace: true });
  };

  if (audioExhausted || session.status === "blocked") {
    return (
      <div className="py-8">
        <QuotaBlockedCard kind="audio" />
      </div>
    );
  }

  return (
    <div className="flex h-full flex-col">
      {/* Sticky header + intro (WhatsApp-style top bar) */}
      <div className="shrink-0 space-y-3 pb-3 pt-4">
        <div className="flex items-center justify-between gap-2">
          <h1 className="font-display text-lg font-extrabold text-text">
            {t(uiLang, "nav.translate")}
          </h1>
          <div className="flex items-center gap-2">
            {session.remaining != null && (
              <span className="inline-flex items-center gap-1 rounded-full bg-surface-2 px-2.5 py-1 text-xs font-bold tabular-nums text-text-muted">
                <Clock className="size-3.5" aria-hidden />
                {t(uiLang, "translator.left", { t: fmtRemaining(session.remaining) })}
              </span>
            )}
            {session.turns.length > 0 && (
              <button
                type="button"
                onClick={startNew}
                className="inline-flex items-center gap-1 rounded-full bg-primary/10 px-2.5 py-1 text-xs font-bold text-primary
                           hover:bg-primary/20 focus-visible:outline-2 focus-visible:outline-brand"
              >
                <Plus className="size-3.5" aria-hidden />
                {t(uiLang, "translator.new")}
              </button>
            )}
          </div>
        </div>
        {translatorIntro.show && (
          <PageIntro
            icon={<Languages className="size-5" aria-hidden />}
            title={t(uiLang, "intro.translator.title")}
            description={t(uiLang, "intro.translator.desc")}
            onClose={translatorIntro.dismiss}
          />
        )}
      </div>

      {/* Scrolling chat (the only scroll region; follows the latest bubble) */}
      <ChatTranscript
        turns={session.turns}
        partial={session.partial}
        status={session.status}
        emptyHint={t(uiLang, "translator.empty")}
        thinkingLabel={t(uiLang, "translator.thinking")}
        onReplay={session.replay}
      />

      {/* Sticky bottom: error + talk dock (sits above the nav bar) */}
      <div className="shrink-0 space-y-2 pb-3 pt-2">
        {session.status === "error" && (
          <div className="flex flex-col items-center gap-2" role="alert">
            <p className="text-center text-sm text-text-muted">
              {t(uiLang, session.error === "not-allowed" ? "translator.micBlocked" : "translator.errorGeneric")}
            </p>
            <Button variant="ghost" onClick={session.reconnect}>
              {t(uiLang, "common.retry")}
            </Button>
          </div>
        )}
        <TalkDock
          uiLang={uiLang}
          status={session.status}
          activeSide={session.activeSide}
          hint={
            session.status === "connecting"
              ? t(uiLang, "translator.connecting")
              : t(uiLang, "translator.hint")
          }
          youLabel={t(uiLang, "translator.you")}
          onTalk={session.talk}
          onStop={session.stop}
        />
      </div>
    </div>
  );
}

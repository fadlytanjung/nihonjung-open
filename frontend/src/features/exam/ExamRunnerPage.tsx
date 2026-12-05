import { useQueryClient } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, LogOut, Timer } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useNavigate, useParams } from "react-router-dom";

import { examApi } from "@/entities/exam/api";
import { examKeys, useExamSession, useSessionUpdate } from "@/entities/exam/hooks";
import type { ExamSession, ItemFeedback } from "@/entities/exam/types";
import { ApiError } from "@/shared/api/client";
import { t, useLang } from "@/shared/i18n";
import { cn } from "@/shared/lib/cn";
import { Button3D } from "@/shared/ui/Button3D";
import { FullScreenSpinner } from "@/shared/ui/Spinner";

import { ExamItemCard } from "./ExamItemCard";
import { FeedbackPanel } from "./FeedbackPanel";
import { ExamResults } from "./ExamResults";
import { clock, itemsOf, msLeft, phase, unanswered } from "./model/view";

/** Full-screen exam runner (spec 005, AC-005-4/5/6): one route for mock exams and practice. */
export function ExamRunnerPage() {
  const { sessionId = "" } = useParams();
  const lang = useLang();
  const { data, isLoading, error, refetch } = useExamSession(sessionId);

  if (isLoading) return <FullScreenSpinner />;
  if (error || !data) {
    return (
      <Shell>
        <p className="p-6 text-center">{t(lang, "exam.error")}</p>
        <Button3D className="mx-auto block" onClick={() => void refetch()}>{t(lang, "exam.retry")}</Button3D>
      </Shell>
    );
  }
  const p = phase(data);
  if (p.kind === "result") return <Shell><ExamResults session={data} /></Shell>;
  if (p.kind === "break") return <Shell><BreakView session={data} done={p.done} next={p.next} minutes={p.minutes} /></Shell>;
  return <Shell><SectionView key={`${data.id}:${p.n}`} session={data} sectionN={p.n} /></Shell>;
}

function Shell({ children }: { children: ReactNode }) {
  return (
    <div className="min-h-dvh bg-bg-app">
      <div className="mx-auto min-h-dvh max-w-[480px] bg-bg text-text">{children}</div>
    </div>
  );
}

function BreakView({ session, done, next, minutes }: { session: ExamSession; done: number; next: number; minutes: number }) {
  const lang = useLang();
  const update = useSessionUpdate();
  const [busy, setBusy] = useState(false);
  return (
    <div className="flex min-h-dvh flex-col items-center justify-center gap-4 p-6 text-center">
      <p className="text-5xl" aria-hidden>🍵</p>
      <h1 className="font-display text-2xl font-extrabold">{t(lang, "exam.runner.breakTitle", { n: done })}</h1>
      <p className="text-text-muted">{t(lang, "exam.runner.breakBody", { m: minutes })}</p>
      <p className="font-semibold" lang="ja">{session.sections.find((s) => s.n === next)?.title}</p>
      <Button3D
        className="w-full"
        disabled={busy}
        onClick={() => {
          setBusy(true);
          examApi.openSection(session.id, next).then(update).finally(() => setBusy(false));
        }}
      >
        {t(lang, "exam.runner.startPart", { n: next })}
      </Button3D>
    </div>
  );
}

function SectionView({ session, sectionN }: { session: ExamSession; sectionN: number }) {
  const lang = useLang();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const update = useSessionUpdate();
  const items = useMemo(() => itemsOf(session, sectionN), [session, sectionN]);
  const section = session.sections.find((s) => s.n === sectionN);
  const [pos, setPos] = useState(() => Math.max(0, items.findIndex((i) => i.choice === null)));
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const item = items[Math.min(pos, items.length - 1)];

  // Server clock offset, taken when this payload arrived.
  const offset = useRef(Date.parse(session.server_now) - Date.now());
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    if (!section?.deadline) return;
    const id = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [section?.deadline]);
  const left = msLeft(section?.deadline ?? null, now, offset.current);

  const closing = useRef(false);
  const closePart = () => {
    if (closing.current) return;
    closing.current = true;
    setBusy(true);
    examApi
      .closeSection(session.id, sectionN)
      .then(update)
      .catch(() => {
        closing.current = false;
        void qc.invalidateQueries({ queryKey: examKeys.session(session.id) });
      })
      .finally(() => setBusy(false));
  };
  useEffect(() => {
    if (left === 0) closePart();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [left]);

  const finishPractice = () => {
    setBusy(true);
    examApi.submit(session.id).then(update).finally(() => setBusy(false));
  };

  const choose = (choice: number) => {
    if (!item || busy) return;
    if (session.mode === "practice" && item.feedback) return; // the first answer stands
    const patch = (s: ExamSession, fb: ItemFeedback | null): ExamSession => ({
      ...s,
      items: s.items.map((i) => (i.index === item.index ? { ...i, choice, feedback: fb ?? i.feedback } : i)),
    });
    qc.setQueryData<ExamSession>(examKeys.session(session.id), (s) => (s ? patch(s, null) : s));
    examApi
      .answer(session.id, item.index, choice)
      .then((r) => qc.setQueryData<ExamSession>(examKeys.session(session.id), (s) => (s ? patch(s, r.feedback) : s)))
      .catch((e) => {
        if (e instanceof ApiError && e.status === 409) setNotice(t(lang, "exam.runner.closed"));
        void qc.invalidateQueries({ queryKey: examKeys.session(session.id) });
      });
  };

  if (!item) return null;
  const isSim = session.mode === "simulation";
  const missing = unanswered(items);

  return (
    <div className="flex min-h-dvh flex-col">
      <header className="sticky top-0 z-10 border-b border-border bg-bg/95 px-4 py-2 backdrop-blur">
        <div className="flex items-center justify-between gap-2">
          <button
            type="button"
            onClick={() => navigate("/exam")}
            className="flex items-center gap-1 rounded-[var(--radius-md)] px-2 py-1 text-sm text-text-muted hover:bg-surface-2"
          >
            <LogOut className="size-4" aria-hidden /> {t(lang, "exam.runner.leave")}
          </button>
          {left !== null && (
            <span
              className={cn("flex items-center gap-1 font-mono text-lg font-bold", left < 60_000 && "text-error")}
              role="timer"
              aria-label={t(lang, "exam.runner.timeLeft")}
            >
              <Timer className="size-4" aria-hidden /> {clock(left)}
            </span>
          )}
        </div>
        <p className="mt-1 text-sm font-semibold" lang="ja">
          {isSim && <span className="text-text-muted">{t(lang, "exam.runner.part", { n: sectionN, t: session.sections.length })} · </span>}
          {section?.title}
        </p>
      </header>

      <main className="flex-1 space-y-4 p-4">
        {notice && <p className="rounded-[var(--radius-md)] bg-warning/15 px-3 py-2 text-sm" role="status">{notice}</p>}
        {session.shortfall.length > 0 && pos === 0 && (
          <p className="text-xs text-text-muted">{t(lang, "exam.runner.shortfall")}</p>
        )}
        <p className="text-xs text-text-muted">{t(lang, "exam.runner.question", { n: pos + 1, t: items.length })}</p>
        <ExamItemCard
          key={item.index}
          sessionId={session.id}
          mode={session.mode}
          item={item}
          disabled={busy || (session.mode === "practice" && !!item.feedback)}
          onChoose={choose}
          revealed={item.feedback?.options ?? null}
          below={session.mode === "practice" && item.feedback ? <FeedbackPanel feedback={item.feedback} audio={item.audio} /> : null}
        />
      </main>

      <footer className="sticky bottom-0 space-y-3 border-t border-border bg-bg/95 p-4 backdrop-blur">
        <div className="flex gap-2">
          <Button3D variant="ghost" className="flex-1" disabled={pos === 0} onClick={() => setPos((p) => p - 1)}>
            <ChevronLeft className="inline size-4" aria-hidden /> {t(lang, "exam.runner.prev")}
          </Button3D>
          <Button3D variant="ghost" className="flex-1" disabled={pos >= items.length - 1} onClick={() => setPos((p) => p + 1)}>
            {t(lang, "exam.runner.next")} <ChevronRight className="inline size-4" aria-hidden />
          </Button3D>
        </div>
        <details>
          <summary className="cursor-pointer text-sm font-semibold">{t(lang, "exam.runner.sheet")}</summary>
          <ol className="mt-2 grid grid-cols-8 gap-1">
            {items.map((i, k) => (
              <li key={i.index}>
                <button
                  type="button"
                  onClick={() => setPos(k)}
                  aria-current={k === pos}
                  aria-label={`${k + 1}`}
                  className={cn(
                    "grid h-9 w-full place-items-center rounded-[var(--radius-md)] border text-xs font-bold",
                    i.choice !== null ? "border-primary bg-primary text-cream" : "border-border bg-surface",
                    i.feedback && !i.feedback.correct && "border-error bg-error text-cream",
                    i.feedback?.correct && "border-success bg-success text-cream",
                    k === pos && "ring-2 ring-text",
                  )}
                >
                  {k + 1}
                </button>
              </li>
            ))}
          </ol>
        </details>
        {isSim ? (
          confirm ? (
            <div className="space-y-2 rounded-[var(--radius-md)] border border-warning/50 bg-warning/10 p-3" role="alertdialog">
              <p className="text-sm">{t(lang, "exam.runner.endConfirm", { n: missing })}</p>
              <div className="flex gap-2">
                <Button3D variant="ghost" className="flex-1" onClick={() => setConfirm(false)}>{t(lang, "exam.runner.cancel")}</Button3D>
                <Button3D variant="accent" className="flex-1" disabled={busy} onClick={closePart}>{t(lang, "exam.runner.confirmEnd")}</Button3D>
              </div>
            </div>
          ) : (
            <Button3D variant="accent" className="w-full" disabled={busy} onClick={() => setConfirm(true)}>
              {t(lang, "exam.runner.endPart")}
            </Button3D>
          )
        ) : (
          <Button3D variant="success" className="w-full" disabled={busy} onClick={finishPractice}>
            {t(lang, "exam.runner.finish")}
          </Button3D>
        )}
      </footer>
    </div>
  );
}

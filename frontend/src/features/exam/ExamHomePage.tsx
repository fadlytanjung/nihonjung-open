import { ClipboardCheck, Headphones, History, RotateCcw, Timer } from "lucide-react";
import { useNavigate } from "react-router-dom";

import { useExamHistory, useExamPrediction, useExamReview, useStartExam } from "@/entities/exam/hooks";
import type { ExamMode, PredictedSection, Prediction } from "@/entities/exam/types";
import { t, useLang, type Lang } from "@/shared/i18n";
import { cn } from "@/shared/lib/cn";
import { Button3D } from "@/shared/ui/Button3D";
import { Card } from "@/shared/ui/Card";
import { Skeleton } from "@/shared/ui/Skeleton";

import { likelihoodPercent, MONDAI, openSimulation, rangeBar, SECTIONS } from "./model/view";

/** Exam practice home (spec 005, AC-005-10/12/13): prediction, modes, review, history. */
export function ExamHomePage() {
  const lang = useLang();
  const navigate = useNavigate();
  const history = useExamHistory();
  const prediction = useExamPrediction();
  const review = useExamReview();
  const start = useStartExam();
  const resume = openSimulation(history.data?.items ?? []);

  const go = (mode: ExamMode, scope?: string) =>
    start.mutate({ mode, scope }, { onSuccess: (s) => navigate(`/exam/run/${s.id}`) });

  return (
    <div className="space-y-4 py-4">
      <header>
        <h1 className="font-display text-2xl font-extrabold">📝 {t(lang, "exam.title")}</h1>
        <p className="mt-1 text-sm text-text-muted">{t(lang, "exam.intro")}</p>
      </header>

      <PredictionCard lang={lang} data={prediction.data} loading={prediction.isLoading} failed={!!prediction.error} />

      <Card elevated className="space-y-3">
        <div className="flex items-center gap-2">
          <Timer className="size-5 text-primary" aria-hidden />
          <h2 className="font-display text-lg font-bold">{t(lang, "exam.simulation.title")}</h2>
        </div>
        <p className="text-sm text-text-muted">{t(lang, "exam.simulation.desc")}</p>
        {resume ? (
          <Button3D className="w-full" onClick={() => navigate(`/exam/run/${resume.id}`)}>
            {t(lang, "exam.simulation.resume")}
          </Button3D>
        ) : (
          <Button3D className="w-full" disabled={start.isPending} onClick={() => go("simulation")}>
            {t(lang, "exam.simulation.start")}
          </Button3D>
        )}
      </Card>

      <Card className="space-y-3">
        <div className="flex items-center gap-2">
          <Headphones className="size-5 text-secondary" aria-hidden />
          <h2 className="font-display text-lg font-bold">{t(lang, "exam.practice.title")}</h2>
        </div>
        <p className="text-sm text-text-muted">{t(lang, "exam.practice.desc")}</p>
        <div className="grid grid-cols-3 gap-2">
          {SECTIONS.map((s) => (
            <button
              key={s.id}
              type="button"
              disabled={start.isPending}
              onClick={() => go("practice", s.id)}
              className="rounded-[var(--radius-md)] border border-border bg-surface-2 px-2 py-3 text-sm font-bold
                         hover:border-primary focus-visible:outline-2 focus-visible:outline-primary disabled:opacity-50"
            >
              {s.ja}
            </button>
          ))}
        </div>
        <details className="rounded-[var(--radius-md)] border border-border px-3 py-2">
          <summary className="cursor-pointer text-sm font-semibold">{t(lang, "exam.practice.byType")}</summary>
          <ul className="mt-2 grid gap-1">
            {MONDAI.map((m) => (
              <li key={m.id}>
                <button
                  type="button"
                  disabled={start.isPending}
                  onClick={() => go("practice", m.id)}
                  className="w-full rounded-[var(--radius-md)] px-2 py-1.5 text-left text-sm hover:bg-surface-2
                             focus-visible:outline-2 focus-visible:outline-primary disabled:opacity-50"
                >
                  {m.ja}
                </button>
              </li>
            ))}
          </ul>
        </details>
        {start.isError && <p className="text-sm text-error" role="alert">{t(lang, "exam.error")}</p>}
      </Card>

      <Card className="space-y-3">
        <div className="flex items-center gap-2">
          <RotateCcw className="size-5 text-accent" aria-hidden />
          <h2 className="font-display text-lg font-bold">{t(lang, "exam.review.title")}</h2>
        </div>
        {review.data && review.data.items.length > 0 ? (
          <>
            <p className="text-sm">{t(lang, "exam.review.count", { n: review.data.items.length })}</p>
            <div className="flex gap-2">
              <Button3D variant="accent" className="flex-1" disabled={start.isPending} onClick={() => go("practice", "review")}>
                {t(lang, "exam.review.start")}
              </Button3D>
              <Button3D variant="ghost" className="flex-1" onClick={() => navigate("/exam/review")}>
                {t(lang, "exam.review.list")}
              </Button3D>
            </div>
          </>
        ) : (
          <p className="text-sm text-text-muted">{t(lang, "exam.review.empty")}</p>
        )}
      </Card>

      <Card className="space-y-2">
        <div className="flex items-center gap-2">
          <History className="size-5 text-text-muted" aria-hidden />
          <h2 className="font-display text-lg font-bold">{t(lang, "exam.history.title")}</h2>
        </div>
        {history.isLoading && <Skeleton className="h-12 w-full" />}
        {history.data?.items.length === 0 && <p className="text-sm text-text-muted">{t(lang, "exam.history.empty")}</p>}
        <ul className="divide-y divide-border">
          {history.data?.items.map((h) => (
            <li key={h.id}>
              <button
                type="button"
                onClick={() => navigate(`/exam/run/${h.id}`)}
                className="flex w-full items-center justify-between gap-3 py-2 text-left text-sm hover:bg-surface-2
                           focus-visible:outline-2 focus-visible:outline-primary"
              >
                <span>
                  <span className="font-semibold">
                    {h.mode === "simulation" ? t(lang, "exam.history.simulation") : t(lang, "exam.history.practice")}
                  </span>
                  {h.scope && <span className="text-text-muted"> · {scopeLabel(h.scope)}</span>}
                  <span className="block text-xs text-text-muted">{new Date(h.created_at).toLocaleString(lang)}</span>
                </span>
                <span className="text-right">
                  {h.status === "open" ? (
                    <span className="text-xs font-semibold text-primary">{t(lang, "exam.history.resume")}</span>
                  ) : h.scores?.total ? (
                    <span className={cn("font-bold", h.scores.total.passed ? "text-success" : "text-error")}>
                      {h.scores.total.score}/{h.scores.total.max}
                    </span>
                  ) : (
                    <span className="text-xs text-text-muted">
                      {t(lang, "exam.history.answered", { a: h.answered, t: h.total })}
                    </span>
                  )}
                </span>
              </button>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

function scopeLabel(scope: string): string {
  return SECTIONS.find((s) => s.id === scope)?.ja ?? MONDAI.find((m) => m.id === scope)?.ja ?? "↺";
}

function PredictionCard({ lang, data, loading, failed }: { lang: Lang; data?: Prediction; loading: boolean; failed: boolean }) {
  return (
    <Card elevated className="space-y-3">
      <div className="flex items-center gap-2">
        <ClipboardCheck className="size-5 text-success" aria-hidden />
        <h2 className="font-display text-lg font-bold">{t(lang, "exam.prediction.title")}</h2>
      </div>
      <p className="text-xs font-semibold text-text-muted">{t(lang, "exam.estimateLabel")}</p>
      {loading && <Skeleton className="h-24 w-full" />}
      {failed && <p className="text-sm text-error">{t(lang, "exam.error")}</p>}
      {data && (
        <>
          <PredictionRow lang={lang} label={`言語知識・読解 · ${t(lang, "exam.section.language")}`} p={data.language}
                         answered={data.answered.language} min={data.min_items} />
          <PredictionRow lang={lang} label={`聴解 · ${t(lang, "exam.section.listening")}`} p={data.listening}
                         answered={data.answered.listening} min={data.min_items} />
          {data.total && <PredictionRow lang={lang} label={t(lang, "exam.section.total")} p={data.total} answered={0} min={0} />}
          {data.pass_likelihood !== null && (
            <p className="text-base font-bold">
              {t(lang, "exam.prediction.likelihood", { p: likelihoodPercent(data.pass_likelihood) })}
            </p>
          )}
        </>
      )}
    </Card>
  );
}

function PredictionRow({ lang, label, p, answered, min }: {
  lang: Lang; label: string; p: PredictedSection | null; answered: number; min: number;
}) {
  if (!p) {
    return (
      <div className="text-sm">
        <div className="font-semibold">{label}</div>
        <p className="text-text-muted">{t(lang, "exam.prediction.notEnough", { n: min, a: answered })}</p>
      </div>
    );
  }
  const bar = rangeBar(p);
  return (
    <div className="text-sm">
      <div className="flex items-baseline justify-between gap-2">
        <span className="font-semibold">{label}</span>
        <span>
          <b className="text-base">{p.estimate}</b>/{p.max}{" "}
          <span className="text-xs text-text-muted">{t(lang, "exam.prediction.range", { low: p.low, high: p.high })}</span>
        </span>
      </div>
      <div className="relative mt-1 h-3 rounded-full bg-surface-2" aria-hidden>
        <div
          className={cn("absolute inset-y-0 rounded-full", bar.safe ? "bg-success/40" : "bg-warning/40")}
          style={{ left: `${bar.left}%`, width: `${Math.max(bar.width, 1)}%` }}
        />
        <div className="absolute inset-y-[-2px] w-1 rounded bg-text" style={{ left: `calc(${bar.estimate}% - 2px)` }} />
        <div className="absolute inset-y-[-4px] w-0.5 bg-error" style={{ left: `${bar.mark}%` }} />
      </div>
      <div className="mt-0.5 text-right text-xs text-text-muted">{t(lang, "exam.passMark", { n: p.pass_mark })}</div>
    </div>
  );
}

import { useNavigate } from "react-router-dom";

import { useStartExam } from "@/entities/exam/hooks";
import type { ExamItemView, ExamSession, SectionScore } from "@/entities/exam/types";
import { t, useLang } from "@/shared/i18n";
import { cn } from "@/shared/lib/cn";
import { Button3D } from "@/shared/ui/Button3D";
import { Card } from "@/shared/ui/Card";

import { ItemReview } from "./ItemReview";
import { mondaiLabel, rightCount, share } from "./model/view";

/** Results of a submitted session (spec 005, AC-005-7/8): scores, breakdown, weakest, walkthrough. */
export function ExamResults({ session }: { session: ExamSession }) {
  const lang = useLang();
  const navigate = useNavigate();
  const start = useStartExam();
  const r = session.result;
  if (!r) return null;
  const { correct, total } = rightCount(r);
  const practice = (mondai: string) =>
    start.mutate({ mode: "practice", scope: mondai }, { onSuccess: (s) => navigate(`/exam/run/${s.id}`) });

  return (
    <div className="space-y-4 p-4">
      <header>
        <h1 className="font-display text-2xl font-extrabold">{t(lang, "exam.result.title")}</h1>
        <p className="text-xs font-semibold text-text-muted">{t(lang, "exam.estimateLabel")}</p>
      </header>

      {r.passed !== null && (
        <p
          className={cn(
            "rounded-[var(--radius-lg)] p-4 text-center text-xl font-extrabold motion-safe:animate-[pop-in_300ms_ease-out]",
            r.passed ? "bg-success/15 text-success" : "bg-warning/15 text-text",
          )}
        >
          {r.passed ? t(lang, "exam.result.passed") : t(lang, "exam.result.notYet")}
        </p>
      )}

      <Card elevated className="space-y-3">
        {r.scores.language && <ScoreRow label={`言語知識・読解 · ${t(lang, "exam.section.language")}`} s={r.scores.language} />}
        {r.scores.listening && <ScoreRow label={`聴解 · ${t(lang, "exam.section.listening")}`} s={r.scores.listening} />}
        {r.scores.total && <ScoreRow label={t(lang, "exam.section.total")} s={r.scores.total} big />}
        <p className="text-sm font-semibold">
          {t(lang, "exam.result.practiceScore", { c: correct, t: total })} ({share(correct, total)}%)
        </p>
      </Card>

      {r.weakest.length > 0 && (
        <Card className="space-y-2">
          <h2 className="font-display text-lg font-bold">{t(lang, "exam.result.weakest")}</h2>
          <div className="flex flex-wrap gap-2">
            {r.weakest.map((m) => (
              <button
                key={m}
                type="button"
                disabled={start.isPending}
                onClick={() => practice(m)}
                className="rounded-full border-2 border-accent bg-accent/10 px-3 py-1.5 text-sm font-bold
                           focus-visible:outline-2 focus-visible:outline-primary disabled:opacity-50"
                lang="ja"
              >
                {mondaiLabel(m)} →
              </button>
            ))}
          </div>
        </Card>
      )}

      <Card className="space-y-2">
        <h2 className="font-display text-lg font-bold">{t(lang, "exam.result.byType")}</h2>
        <ul className="space-y-2">
          {r.by_mondai.map((m) => (
            <li key={m.mondai} className="text-sm">
              <div className="flex justify-between gap-2" lang="ja">
                <span>{m.title}</span>
                <span className="font-bold">{m.correct}/{m.total}</span>
              </div>
              <div className="mt-1 h-2 rounded-full bg-surface-2" aria-hidden>
                <div
                  className={cn("h-2 rounded-full", share(m.correct, m.total) >= 60 ? "bg-success" : "bg-warning")}
                  style={{ width: `${share(m.correct, m.total)}%` }}
                />
              </div>
            </li>
          ))}
        </ul>
      </Card>

      <section className="space-y-3">
        <h2 className="font-display text-lg font-bold">{t(lang, "exam.result.walkthrough")}</h2>
        {session.items.map((item, k) => <WalkthroughItem key={item.index} n={k + 1} item={item} />)}
      </section>

      <Button3D className="w-full" onClick={() => navigate("/exam")}>{t(lang, "exam.result.home")}</Button3D>
    </div>
  );
}

function ScoreRow({ label, s, big }: { label: string; s: SectionScore; big?: boolean }) {
  const lang = useLang();
  return (
    <div className="text-sm">
      <div className="flex items-baseline justify-between gap-2">
        <span className="font-semibold">{label}</span>
        <span className={cn("font-extrabold", big ? "text-2xl" : "text-lg", s.passed ? "text-success" : "text-error")}>
          {s.score}/{s.max}
        </span>
      </div>
      <div className="relative mt-1 h-3 rounded-full bg-surface-2" aria-hidden>
        <div className={cn("h-3 rounded-full", s.passed ? "bg-success" : "bg-error")} style={{ width: `${(s.score / s.max) * 100}%` }} />
        <div className="absolute inset-y-[-3px] w-0.5 bg-text" style={{ left: `${(s.pass_mark / s.max) * 100}%` }} />
      </div>
      <div className="mt-0.5 text-right text-xs text-text-muted">{t(lang, "exam.passMark", { n: s.pass_mark })}</div>
    </div>
  );
}

/** One item of the walkthrough: right or not, every choice and the explanation, readable (AC-005-14/15). */
function WalkthroughItem({ n, item }: { n: number; item: ExamItemView }) {
  const fb = item.feedback;
  if (!fb) return null;
  return (
    <Card padding="sm">
      <ItemReview
        d={{
          heading: `${n}. ${item.mondai_title} · ${item.kind}`, prompt: item.prompt, build: item.build,
          passage: item.passage, audio: item.audio, options: fb.options, answer: fb.answer, choice: item.choice,
          correct: fb.correct, explanation: fb.explanation, explanation_en: fb.explanation_en, reading: fb.reading,
        }}
      />
    </Card>
  );
}

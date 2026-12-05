import { useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { X } from "lucide-react";

import type { AnswerPayload, AnswerResult, FeedbackReason } from "@/entities/lessons/types";
import { t, useLang } from "@/shared/i18n";
import { Button3D } from "@/shared/ui/Button3D";
import { Sheet } from "@/shared/ui/Sheet";
import { FullScreenSpinner } from "@/shared/ui/Spinner";

import { useAnswerExercise, useLessonSession, useReportExercise } from "../hooks";
import { CompletionScreen } from "./CompletionScreen";
import { lessonCorrect, lessonTap, lessonWrong } from "./effects";
import { ExerciseView, type ExpectedShape } from "./ExerciseView";
import { LessonProgressBar } from "./LessonProgressBar";
import { ResultBanner } from "./ResultBanner";
import { ExplanationSheet, ReportSheet } from "./Sheets";

/** The in-lesson runner (FE 32): one frozen PART, one exercise at a time, server-authoritative
 * grading, a full-bleed result banner, and a completion roll-up. Full-screen, centered column. */
export function LessonPlayer() {
  const { chapterId = "" } = useParams();
  const lang = useLang();
  const navigate = useNavigate();
  // `partOverride` lets "next part" advance explicitly (so a replay walks 1→2→3, not back to the
  // server's "first not-done" which loops on an already-completed chapter). Undefined = current part.
  const [partOverride, setPartOverride] = useState<number | undefined>(undefined);
  const { data, isLoading, error } = useLessonSession(chapterId, partOverride);
  const answerMut = useAnswerExercise();
  const report = useReportExercise();

  const [i, setI] = useState(0);
  const [answer, setAnswer] = useState<AnswerPayload | null>(null);
  const [result, setResult] = useState<AnswerResult | null>(null);
  const [stats, setStats] = useState({ correct: 0, answered: 0, xp: 0 });
  const [done, setDone] = useState(false);
  const [quitOpen, setQuitOpen] = useState(false);
  const [reportOpen, setReportOpen] = useState(false);
  const [explainOpen, setExplainOpen] = useState(false);
  const itemStart = useRef<number>(Date.now());
  const sessionStart = useRef<number>(Date.now());

  const sessionId = data?.session.id;
  useEffect(() => {
    if (!data) return;
    setI(data.session.completed);
    setAnswer(null);
    setResult(null);
    setStats({ correct: 0, answered: 0, xp: 0 });
    setDone(false);
    itemStart.current = Date.now();
    sessionStart.current = Date.now();
  }, [sessionId]); // eslint-disable-line react-hooks/exhaustive-deps

  if (isLoading) return <FullScreenSpinner />;
  if (error || !data) {
    return (
      <div className="flex h-dvh flex-col items-center justify-center gap-4 p-6 text-center">
        <p className="text-text">{t(lang, "lessons.loadError")}</p>
        <Button3D onClick={() => navigate("/learn")}>{t(lang, "lessons.done.backToPath")}</Button3D>
      </div>
    );
  }

  const { session, exercises } = data;
  const ex = exercises[i];

  const column = "relative mx-auto flex h-dvh w-full max-w-[480px] flex-col bg-surface";

  if (done || !ex) {
    return (
      <div className="flex min-h-dvh justify-center bg-bg-app">
        <div className={column}>
          <CompletionScreen
            partIndex={session.part_index}
            partsTotal={session.parts_total}
            correct={stats.correct}
            answered={stats.answered}
            xp={stats.xp}
            seconds={Math.max(0, Math.round((Date.now() - sessionStart.current) / 1000))}
            perfect={result?.perfect ?? null}
            chapterDone={result?.chapter_done ?? false}
            onNextPart={() => setPartOverride(session.part_index + 1)}
            onBackToPath={() => navigate("/learn")}
          />
        </div>
      </div>
    );
  }

  const submitAnswer = async (payload: AnswerPayload) => {
    if (!payload || result || answerMut.isPending) return; // ignore double/auto + manual races
    const spoken = "spoken_text" in payload ? payload.spoken_text : undefined;
    const r = await answerMut.mutateAsync({
      exerciseId: ex.id,
      body: {
        session_id: session.id,
        answer: spoken !== undefined ? null : payload,
        lang,
        elapsed_ms: Date.now() - itemStart.current,
        spoken_text: spoken ?? null,
      },
    });
    setResult(r);
    if (r.correct) lessonCorrect();
    else lessonWrong();
    setStats((s) => ({ correct: s.correct + (r.correct ? 1 : 0), answered: s.answered + 1, xp: s.xp + r.xp }));
  };

  const next = () => {
    if (result?.part_done || i + 1 >= exercises.length) {
      setDone(true);
      return;
    }
    setI(i + 1);
    setAnswer(null);
    setResult(null);
    itemStart.current = Date.now();
  };

  const total = exercises.length;
  const progress = Math.min((i + (result ? 1 : 0)) / total, 1);
  const hasExplanation = !!(result?.explanation_id || result?.explanation_en);

  return (
    <div className="flex min-h-dvh justify-center bg-bg-app">
      <div className={column}>
        {/* header: quit + progress */}
        <header className="flex items-center gap-3 px-4 pt-[calc(env(safe-area-inset-top)+3rem)] pb-3">
          <button type="button" aria-label="quit" onClick={() => { lessonTap(); setQuitOpen(true); }} className="text-text-muted">
            <X className="size-6" />
          </button>
          <LessonProgressBar progress={progress} className="min-w-0 flex-1" />
        </header>

        {/* instruction + body — vertically centered with generous (≈80px) breathing room */}
        <main className="flex-1 overflow-y-auto">
          <div className="mx-auto flex min-h-full max-w-120 flex-col justify-center gap-8 px-5 pb-8 pt-20">
            <h1 className="text-center text-xl font-bold text-text">{t(lang, `lessons.inst.${ex.type}` as const)}</h1>
            <ExerciseView
              key={ex.id}
              exercise={ex}
              disabled={!!result}
              graded={result ? { correct: result.correct, expected: result.expected as ExpectedShape } : null}
              onChange={setAnswer}
              onAutoSubmit={submitAnswer}
            />
          </div>
        </main>

        {/* action bar / full-bleed result banner */}
        <footer>
          {result ? (
            <ResultBanner
              result={result}
              hasExplanation={hasExplanation}
              onExplain={() => setExplainOpen(true)}
              onReport={() => setReportOpen(true)}
              onContinue={next}
            />
          ) : (
            <div className="px-5 pb-[calc(env(safe-area-inset-bottom)+5rem)] pt-2">
              <Button3D className="w-full" disabled={!answer || answerMut.isPending} onClick={() => { lessonTap(); void submitAnswer(answer!); }}>
                {t(lang, "lessons.check")}
              </Button3D>
            </div>
          )}
        </footer>

        {/* quit confirm — staying is the primary action; quitting is a muted (bordered) button */}
        <Sheet open={quitOpen} onClose={() => setQuitOpen(false)} title={t(lang, "lessons.quit.title")}>
          <div className="space-y-3">
            <p className="text-sm text-text-muted">{t(lang, "lessons.quit.body")}</p>
            <Button3D className="w-full" onClick={() => setQuitOpen(false)}>{t(lang, "lessons.quit.cancel")}</Button3D>
            <button
              type="button"
              onClick={() => navigate("/learn")}
              className="w-full rounded-2xl border-2 border-border bg-surface py-3 font-bold text-text-muted transition-colors hover:text-text"
            >
              {t(lang, "lessons.quit.confirm")}
            </button>
          </div>
        </Sheet>

        <ReportSheet
          open={reportOpen}
          onClose={() => setReportOpen(false)}
          onSubmit={async (reason: FeedbackReason, comment: string) => {
            await report.mutateAsync({ exerciseId: ex.id, body: { vote: "down", reason, comment, lang } });
          }}
        />
        <ExplanationSheet open={explainOpen} onClose={() => setExplainOpen(false)} result={result} />
      </div>
    </div>
  );
}

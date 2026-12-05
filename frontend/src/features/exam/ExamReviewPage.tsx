import { useNavigate } from "react-router-dom";

import { useExamReview, useStartExam } from "@/entities/exam/hooks";
import { t, useLang } from "@/shared/i18n";
import { Button3D } from "@/shared/ui/Button3D";
import { Card } from "@/shared/ui/Card";
import { Skeleton } from "@/shared/ui/Skeleton";

import { ItemReview } from "./ItemReview";

/** Items whose latest answer was wrong or blank (spec 005, AC-005-9), readable (AC-005-14/15). */
export function ExamReviewPage() {
  const lang = useLang();
  const navigate = useNavigate();
  const { data, isLoading, error } = useExamReview();
  const start = useStartExam();
  const items = data?.items ?? [];

  return (
    <div className="space-y-4 py-4">
      <header className="flex items-center justify-between gap-2">
        <h1 className="font-display text-2xl font-extrabold">{t(lang, "exam.review.title")}</h1>
        <button type="button" onClick={() => navigate("/exam")} className="text-sm font-semibold text-primary">
          {t(lang, "exam.review.back")}
        </button>
      </header>
      {isLoading && <Skeleton className="h-32 w-full" />}
      {error && <p className="text-sm text-error">{t(lang, "exam.error")}</p>}
      {data && items.length === 0 && <p className="text-text-muted">{t(lang, "exam.review.empty")}</p>}
      {items.length > 0 && (
        <Button3D
          variant="accent"
          className="w-full"
          disabled={start.isPending}
          onClick={() => start.mutate({ mode: "practice", scope: "review" }, { onSuccess: (s) => navigate(`/exam/run/${s.id}`) })}
        >
          {t(lang, "exam.review.start")}
        </Button3D>
      )}
      <ul className="space-y-3">
        {items.map((it) => (
          <li key={it.item_id}>
            <Card padding="sm">
              <ItemReview
                d={{
                  heading: it.kind, prompt: it.prompt, build: it.build, passage: it.passage, audio: it.audio,
                  options: it.options, answer: it.answer, choice: it.last_choice, explanation: it.explanation,
                  explanation_en: it.explanation_en, reading: it.reading,
                }}
              />
            </Card>
          </li>
        ))}
      </ul>
    </div>
  );
}

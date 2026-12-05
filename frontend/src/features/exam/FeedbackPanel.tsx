import { CheckCircle2, XCircle } from "lucide-react";

import type { ExamAudio, ItemFeedback } from "@/entities/exam/types";
import { t, useLang } from "@/shared/i18n";
import { cn } from "@/shared/lib/cn";

import { SentenceBlock, Transcript } from "./ItemReview";
import { meaningIn, OPTION_NUMBERS } from "./model/view";
import { Explanation, RubyText } from "./Ruby";

/** Practice feedback right after an answer (spec 005, AC-005-13/14/15): right or not, the key with
 * its reading, the complete sentence, the transcript, and why — in the app language. */
export function FeedbackPanel({ feedback, audio }: { feedback: ItemFeedback; audio?: ExamAudio | null }) {
  const lang = useLang();
  const key = feedback.reading?.options?.[feedback.answer];
  const keyMeaning = key ? meaningIn(lang, key) : null;
  return (
    <div
      role="status"
      className={cn(
        "space-y-2 rounded-[var(--radius-md)] border-2 p-3",
        feedback.correct
          ? "border-success bg-success/10 motion-safe:animate-[pop-in_250ms_ease-out]"
          : "border-error bg-error/10 motion-safe:animate-[shake_300ms_ease-in-out]",
      )}
    >
      <p className="flex items-center gap-2 font-bold">
        {feedback.correct ? <CheckCircle2 className="size-5 text-success" aria-hidden /> : <XCircle className="size-5 text-error" aria-hidden />}
        {feedback.correct ? t(lang, "exam.runner.correct") : t(lang, "exam.runner.wrong")}
      </p>
      {!feedback.correct && (
        <p className="text-sm leading-[2.1]">
          {t(lang, "exam.runner.answerIs", { a: `${OPTION_NUMBERS[feedback.answer]}.` })}{" "}
          <span lang="ja"><RubyText markup={key?.ruby ?? feedback.options[feedback.answer] ?? ""} /></span>
          {key && (key.romaji || keyMeaning) && (
            <span className="text-xs text-text-muted"> ({[key.romaji, keyMeaning?.text].filter(Boolean).join(" · ")})</span>
          )}
        </p>
      )}
      {feedback.reading?.sentence && <SentenceBlock sentence={feedback.reading.sentence} />}
      {audio && <Transcript audio={audio} reading={feedback.reading} />}
      <Explanation fb={feedback} />
    </div>
  );
}

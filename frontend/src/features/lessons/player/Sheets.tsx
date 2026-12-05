import { useState } from "react";

import type { AnswerResult, FeedbackReason } from "@/entities/lessons/types";
import { ExplanationPanel } from "./ExplanationPanel";
import { t, useLang } from "@/shared/i18n";
import { Button3D } from "@/shared/ui/Button3D";
import { Sheet } from "@/shared/ui/Sheet";
import { cn } from "@/shared/lib/cn";

const REASONS: FeedbackReason[] = ["wrong_answer", "bad_audio", "typo", "unclear", "other"];

/** Match ResultBanner footprint so overlay sheets don’t shrink below the graded panel. */
const RESULT_PANEL_MIN =
  "flex min-h-[24vh] flex-col pb-[calc(env(safe-area-inset-bottom)+5rem)]";

/** Learner report — a 👎 is a SIGNAL, queued `pending` and validated by an admin before anything
 * changes (FE 32 §9). No thumbs-up: like Duolingo, the learner only flags a bad item. */
export function ReportSheet({
  open,
  onClose,
  onSubmit,
}: {
  open: boolean;
  onClose: () => void;
  onSubmit: (reason: FeedbackReason, comment: string) => Promise<void>;
}) {
  const lang = useLang();
  const [reason, setReason] = useState<FeedbackReason | null>(null);
  const [comment, setComment] = useState("");
  const [sent, setSent] = useState(false);

  const close = () => {
    setReason(null);
    setComment("");
    setSent(false);
    onClose();
  };

  return (
    <Sheet open={open} onClose={close} title={t(lang, "lessons.report.title")}>
      {sent ? (
        <div className={cn(RESULT_PANEL_MIN, "justify-center gap-2 text-center")}>
          <p className="text-lg font-bold text-text">✓ {t(lang, "lessons.report.thanks.title")}</p>
          <p className="text-sm text-text-muted">{t(lang, "lessons.report.thanks.body")}</p>
        </div>
      ) : (
        <div className={cn(RESULT_PANEL_MIN, "gap-3")}>
          <div className="space-y-2">
            {REASONS.map((r) => (
              <button
                key={r}
                type="button"
                onClick={() => setReason(r)}
                className={cn(
                  "flex w-full items-center gap-2 rounded-[var(--radius-md)] border border-border px-3 py-2 text-left text-text",
                  reason === r && "border-primary ring-2 ring-primary/30",
                )}
              >
                <span className={cn("size-3 rounded-full border", reason === r ? "bg-primary" : "bg-transparent")} />
                {t(lang, `lessons.report.${r}` as const)}
              </button>
            ))}
          </div>
          <textarea
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            placeholder={t(lang, "lessons.report.comment")}
            rows={2}
            className="w-full rounded-[var(--radius-md)] border border-border bg-surface px-3 py-2 text-sm text-text outline-none focus:border-primary"
          />
          <Button3D
            className="w-full"
            disabled={!reason}
            onClick={async () => {
              if (!reason) return;
              await onSubmit(reason, comment);
              setSent(true);
            }}
          >
            {t(lang, "lessons.report.send")}
          </Button3D>
        </div>
      )}
    </Sheet>
  );
}

/** Rich stored explanation (token chips + related vocab) — opened from the result banner. */
export function ExplanationSheet({
  open,
  onClose,
  result,
}: {
  open: boolean;
  onClose: () => void;
  result: AnswerResult | null;
}) {
  const lang = useLang();
  if (!result) return null;
  return (
    <Sheet open={open} onClose={onClose} title={t(lang, "lessons.explanation")}>
      <ExplanationPanel result={result} />
    </Sheet>
  );
}

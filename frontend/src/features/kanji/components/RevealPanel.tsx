import { BookOpen, Check, X } from "lucide-react";
import { motion, useReducedMotion } from "motion/react";

import type { DueCard, FsrsRating } from "@/entities/card/types";
import { ReadingLines } from "@/features/kanji/components/ReadingLines";
import { RatingBar } from "@/features/kanji/components/RatingBar";
import { SavingOverlay } from "@/features/kanji/components/SavingOverlay";
import type { RecallOutcome } from "@/features/kanji/model/types";
import { outcomeLabel, useRecallHistoryStore } from "@/features/kanji/store/recallHistoryStore";
import { feedbackTap } from "@/shared/lib/feedback";
import { t } from "@/shared/i18n";
import { Button } from "@/shared/ui/Button";
import { Card } from "@/shared/ui/Card";
import { cn } from "@/shared/lib/cn";

interface RevealPanelProps {
  card: DueCard;
  index: number;
  total: number;
  uiLang: string;
  outcome: RecallOutcome;
  onRate: (r: FsrsRating) => void;
  onOpenStudy: () => void;
  ratingDisabled?: boolean;
  submitting?: boolean;
  submitTone?: "correct" | "wrong" | "idle";
}

export function RevealPanel({
  card,
  index,
  total,
  uiLang,
  outcome,
  onRate,
  onOpenStudy,
  ratingDisabled,
  submitting,
  submitTone = "idle",
}: RevealPanelProps) {
  const reduce = useReducedMotion();
  const { back } = card;
  const meaning =
    uiLang === "id" && back.meaning_id ? back.meaning_id : back.meaning_en ?? back.meaning_id;
  const historyCount = useRecallHistoryStore(
    (s) => s.entries.filter((x) => x.kanji_char === back.char).length,
  );

  const handleRate = (r: FsrsRating) => {
    feedbackTap();
    onRate(r);
  };

  return (
    <motion.div
      initial={{ opacity: 0, y: 16, scale: 0.97 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      transition={{ type: "spring", stiffness: 360, damping: 30 }}
    >
      <Card
        elevated
        padding="lg"
        className={cn(
          "relative flex min-h-[280px] flex-col gap-4",
          outcome === "correct" && "ring-2 ring-success shadow-[var(--glow-accent)]",
          outcome === "wrong" && "ring-2 ring-error",
          outcome === "skipped" && "ring-2 ring-border",
        )}
      >
        {/* outcome flash overlay — fades out quickly, no persistent visual noise */}
        {outcome === "wrong" && !reduce && (
          <motion.div
            className="pointer-events-none absolute inset-0 rounded-[inherit] bg-error/20"
            initial={{ opacity: 1 }}
            animate={{ opacity: 0 }}
            transition={{ duration: 0.5 }}
          />
        )}
        {outcome === "correct" && !reduce && (
          <motion.div
            className="pointer-events-none absolute inset-0 rounded-[inherit] bg-success/15"
            initial={{ opacity: 1 }}
            animate={{ opacity: 0 }}
            transition={{ duration: 0.6 }}
          />
        )}

        {/* saving overlay — frosted progress animation while POST is in flight */}
        <SavingOverlay show={!!submitting} tone={submitTone} />

        <div className="flex w-full items-center justify-between text-sm font-semibold text-text-muted">
          <span>{index + 1} / {total}</span>
          <motion.span
            initial={reduce ? false : { scale: 0.4, opacity: 0 }}
            animate={reduce ? {} : outcome === "correct" ? { scale: [0.4, 1.15, 1], opacity: 1 } : { scale: 1, opacity: 1 }}
            transition={{ type: "spring", stiffness: 500, damping: outcome === "correct" ? 14 : 28, delay: 0.07 }}
            className={cn(
              "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-bold uppercase",
              outcome === "correct" && "bg-success/15 text-success",
              outcome === "wrong" && "bg-error/15 text-error",
              outcome === "skipped" && "bg-surface-2 text-text-muted",
            )}
          >
            {outcome === "correct" && <Check className="size-3.5" aria-hidden />}
            {outcome === "wrong" && <X className="size-3.5" aria-hidden />}
            {outcomeLabel(outcome, uiLang)}
          </motion.span>
        </div>

        <motion.div
          className="text-center"
          initial={{ opacity: 0, y: 8 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ delay: 0.05, duration: 0.22 }}
        >
          <motion.p
            className={cn(
              "font-jp text-4xl font-bold text-text",
              outcome === "wrong" && !reduce && "animate-[shake_0.4s_ease-in-out]",
            )}
            initial={reduce ? false : { scale: 0.85, opacity: 0 }}
            animate={
              reduce
                ? {}
                : outcome === "correct"
                  ? { scale: [0.85, 1.12, 1], opacity: 1 }
                  : { scale: 1, opacity: 1 }
            }
            transition={{ type: "spring", stiffness: 420, damping: outcome === "correct" ? 12 : 28 }}
          >
            {back.char}
          </motion.p>
          <div className="mt-3">
            <ReadingLines onYomi={back.on_yomi} kunYomi={back.kun_yomi} uiLang={uiLang} />
          </div>
          <p className="mt-2 text-lg font-semibold text-text">{meaning ?? "—"}</p>
          {/* The stored mnemonic is Indonesian material text; an English learner gets a
              localized one in the Explain tab instead (spec 001, AC-001-15). */}
          {back.mnemonic && uiLang === "id" && (
            <p className="mt-1 text-sm text-text-muted">
              <span aria-hidden>🧠 </span>
              {back.mnemonic}
            </p>
          )}
        </motion.div>

        <div className="flex items-center justify-center gap-2">
          <Button variant="ghost" size="sm" className="gap-2" onClick={onOpenStudy}>
            <BookOpen className="size-4" aria-hidden />
            {t(uiLang, "reveal.study")}
          </Button>
        </div>

        {historyCount > 1 && (
          <p className="text-center text-[0.6875rem] text-text-muted">
            {t(uiLang, "reveal.attempts", { n: historyCount })}
          </p>
        )}

        <motion.div
          className="mt-auto"
          initial={{ opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ delay: 0.12, duration: 0.2 }}
        >
          <RatingBar onRate={handleRate} disabled={ratingDisabled} />
        </motion.div>
      </Card>
    </motion.div>
  );
}

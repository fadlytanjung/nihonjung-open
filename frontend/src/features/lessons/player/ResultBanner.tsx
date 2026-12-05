import { motion, useReducedMotion } from "motion/react";
import { BookOpen, Check, Flag, X } from "lucide-react";

import type { AnswerResult } from "@/entities/lessons/types";
import { t, useLang } from "@/shared/i18n";
import { Button3D } from "@/shared/ui/Button3D";
import { RomajiText } from "@/shared/ui/RomajiText";
import { cn } from "@/shared/lib/cn";

import { revealCorrectAnswer } from "./revealCorrectAnswer";

interface ResultBannerProps {
  result: AnswerResult;
  hasExplanation: boolean;
  onExplain: () => void;
  onReport: () => void;
  onContinue: () => void;
}

/** Full-bleed result panel (Duolingo IMG_2829): ✓ "Nicely done!" (green) or a calm, NON-red
 * "Almost!" (neutral/muted — the logout palette), the correct answer, the sentence MEANING, a report
 * flag + explanation reveal, and CONTINUE. Audio lives left-of-sentence, not here. */
export function ResultBanner({ result, hasExplanation, onExplain, onReport, onContinue }: ResultBannerProps) {
  const lang = useLang();
  const reduce = useReducedMotion();
  const ok = result.correct;
  const { ja: correctAnswer, romaji: correctRomaji } = revealCorrectAnswer(result);
  const meaning = (lang === "id" ? result.meaning_id : result.meaning_en) ?? result.meaning_id;

  return (
    <motion.div
      initial={reduce ? false : { y: "100%" }}
      animate={{ y: 0 }}
      transition={{ type: "spring", stiffness: 380, damping: 32 }}
      className={cn("relative overflow-hidden rounded-t-3xl px-4 pb-[calc(env(safe-area-inset-bottom)+5rem)] pt-5", ok ? "bg-success/15" : "bg-accent-edge/15")}
      role="status"
    >
      {/* mirror-realm-style flash on reveal — warm green when correct, soft coral when wrong */}
      {!reduce && (
        <motion.div
          className={cn("pointer-events-none absolute inset-0", ok ? "bg-success/25" : "bg-error/10")}
          initial={{ opacity: 0.9 }}
          animate={{ opacity: 0 }}
          transition={{ duration: ok ? 0.55 : 0.4 }}
          aria-hidden
        />
      )}
      <div className="relative mx-auto w-full max-w-120 space-y-3">
        <div className="flex items-center gap-2">
          <motion.span
            className={cn("flex size-9 items-center justify-center rounded-full text-white", ok ? "bg-success" : "bg-accent")}
            initial={reduce ? false : { scale: 0.4 }}
            animate={reduce ? {} : ok ? { scale: [0.4, 1.2, 1] } : { scale: [0.4, 1.05, 1] }}
            transition={{ type: "spring", stiffness: 500, damping: ok ? 14 : 22 }}
          >
            {ok ? <Check className="size-6" /> : <X className="size-6" />}
          </motion.span>
          <span className={cn("text-lg font-bold", ok ? "text-success" : "text-text")}>
            {ok ? t(lang, "lessons.correct") : t(lang, "lessons.wrong")}
          </span>
          <span className="ml-auto flex items-center gap-1">
            {hasExplanation && (
              <button type="button" onClick={onExplain} aria-label={t(lang, "lessons.explanation")} className="rounded-full p-2 text-text-muted hover:text-text">
                <BookOpen className="size-5" />
              </button>
            )}
            <button type="button" onClick={onReport} aria-label={t(lang, "lessons.report.flag")} className="rounded-full p-2 text-text-muted hover:text-text">
              <Flag className="size-5" />
            </button>
          </span>
        </div>

        {!ok && correctAnswer && (
          <p className="text-text flex flex-col">
            <span className="text-sm font-semibold text-text-muted">{t(lang, "lessons.correctAnswer")} </span>
            <RomajiText ja={correctAnswer} romaji={correctRomaji} jaClassName="font-bold" className="inline-flex align-bottom items-start" />
          </p>
        )}
        {meaning && (
          <p className="text-text">
            <span className="text-sm font-semibold text-text-muted">{t(lang, "lessons.meaning")}: </span>
            {meaning}
          </p>
        )}

        <Button3D variant={ok ? "success" : "accent"} className="w-full" onClick={onContinue}>
          {t(lang, "lessons.next")}
        </Button3D>
      </div>
    </motion.div>
  );
}

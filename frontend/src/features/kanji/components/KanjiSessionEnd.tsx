import { CalendarCheck } from "lucide-react";
import { motion, useReducedMotion } from "motion/react";
import { Link } from "react-router-dom";

import type { Lang } from "@/shared/i18n";
import { t } from "@/shared/i18n";
import { Button } from "@/shared/ui/Button";
import { Button3D } from "@/shared/ui/Button3D";
import { Card } from "@/shared/ui/Card";

interface KanjiSessionEndProps {
  uiLang: Lang;
  completedCount: number;
  totalDue: number;
  deckSize: number;
  onRestart: () => void;
}

/**
 * The two ways a kanji session ends — visually distinct on purpose:
 *  • Complete: you just reviewed cards → celebratory card + "review more".
 *  • Empty:    nothing was due → calm "all caught up" card, no false celebration.
 */
export function KanjiSessionEnd({
  uiLang,
  completedCount,
  totalDue,
  deckSize,
  onRestart,
}: KanjiSessionEndProps) {
  const reduce = useReducedMotion();
  const isComplete = completedCount > 0;
  const doneForToday = (
    <Link to="/">
      <Button variant="ghost" className="w-full">
        {t(uiLang, "kanji.doneForToday")}
      </Button>
    </Link>
  );

  if (isComplete) {
    const more = totalDue > 0 ? t(uiLang, "kanji.sessionMoreDue", { due: totalDue }) : t(uiLang, "kanji.sessionAllCaughtUp");
    return (
      <div className="flex flex-col items-center gap-6 py-12 text-center">
        <Card elevated padding="lg" className="relative w-full overflow-hidden">
          {!reduce && (
            <motion.div
              className="pointer-events-none absolute inset-0 bg-success/10"
              initial={{ opacity: 0.9 }}
              animate={{ opacity: 0 }}
              transition={{ duration: 0.65 }}
              aria-hidden
            />
          )}
          <motion.p
            className="relative text-5xl"
            aria-hidden
            initial={reduce ? false : { scale: 0, rotate: -20 }}
            animate={{ scale: 1, rotate: 0 }}
            transition={{ type: "spring", stiffness: 260, damping: 14 }}
          >
            🎉
          </motion.p>
          <motion.h1
            className="relative mt-2 font-display text-xl font-extrabold text-text"
            initial={reduce ? false : { y: 10, opacity: 0 }}
            animate={{ y: 0, opacity: 1 }}
            transition={{ delay: 0.12 }}
          >
            {t(uiLang, "kanji.sessionComplete")}
          </motion.h1>
          <p className="relative mt-2 text-sm leading-relaxed text-text-muted">
            {t(uiLang, "kanji.sessionCompleteDetail", { count: completedCount, more })}
          </p>
        </Card>
        <div className="flex w-full max-w-xs flex-col gap-3">
          <Button3D onClick={onRestart}>
            {t(uiLang, totalDue > 0 ? "kanji.reviewMore" : "kanji.checkAgain")}
          </Button3D>
          {doneForToday}
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-col items-center gap-6 py-12 text-center">
      <Card padding="lg" className="w-full border-dashed">
        <div
          className="mx-auto flex size-16 items-center justify-center rounded-full bg-surface-2 text-text-muted"
          aria-hidden
        >
          <CalendarCheck className="size-8" />
        </div>
        <h1 className="mt-4 font-display text-xl font-extrabold text-text">
          {t(uiLang, "kanji.emptyTitle")}
        </h1>
        <p className="mt-2 text-sm leading-relaxed text-text-muted">
          {deckSize > 0
            ? t(uiLang, "kanji.emptyBody", { deck: deckSize })
            : t(uiLang, "kanji.deckSettingUp")}
        </p>
      </Card>
      <div className="flex w-full max-w-xs flex-col gap-3">
        {deckSize > 0 && (
          <Button3D onClick={onRestart}>{t(uiLang, "kanji.checkAgain")}</Button3D>
        )}
        {doneForToday}
      </div>
    </div>
  );
}

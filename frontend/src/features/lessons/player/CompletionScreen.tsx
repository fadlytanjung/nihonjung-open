import { useEffect } from "react";
import { motion, useReducedMotion } from "motion/react";

import { t, useLang } from "@/shared/i18n";
import { lessonComplete } from "./effects";
import { Button3D } from "@/shared/ui/Button3D";

interface CompletionScreenProps {
  partIndex: number;
  partsTotal: number;
  correct: number;
  answered: number;
  xp: number;
  seconds: number;
  perfect: boolean | null;
  chapterDone: boolean;
  onNextPart: () => void;
  onBackToPath: () => void;
}

/** End-of-part roll-up (FE 32 §8, Duolingo IMG_2807): vertically-centered celebration — animated
 * mascot, a celebratory title, and three colored stat chips (XP / accuracy / time). */
export function CompletionScreen({
  partIndex,
  partsTotal,
  correct,
  answered,
  xp,
  seconds,
  perfect,
  chapterDone,
  onNextPart,
  onBackToPath,
}: CompletionScreenProps) {
  const lang = useLang();
  const reduce = useReducedMotion();

  useEffect(() => {
    lessonComplete();
  }, []);
  const accuracy = answered > 0 ? Math.round((correct / answered) * 100) : 0;
  const hasNext = !chapterDone && partIndex + 1 < partsTotal;
  const mm = Math.floor(seconds / 60);
  const ss = String(seconds % 60).padStart(2, "0");

  const title = chapterDone
    ? t(lang, "lessons.chapterDone.title")
    : perfect
      ? t(lang, "lessons.done.titlePerfect")
      : accuracy >= 80
        ? t(lang, "lessons.done.titleGood")
        : t(lang, "lessons.done.title");
  const subtitle = chapterDone ? t(lang, "lessons.chapterDone.subtitle") : t(lang, "lessons.done.subtitle");

  return (
    <div className="flex h-dvh flex-col items-center justify-center gap-6 px-6 text-center">
      <motion.div
        className="text-7xl"
        aria-hidden
        initial={reduce ? false : { scale: 0, rotate: -20 }}
        animate={{ scale: 1, rotate: 0 }}
        transition={{ type: "spring", stiffness: 260, damping: 14 }}
      >
        {chapterDone ? "🎊" : perfect ? "🏆" : "🎉"}
      </motion.div>

      <div className="space-y-1">
        <motion.h1
          className="text-3xl font-extrabold text-primary"
          initial={reduce ? false : { y: 12, opacity: 0 }}
          animate={{ y: 0, opacity: 1 }}
          transition={{ delay: 0.1 }}
        >
          {title}
        </motion.h1>
        <p className="text-sm text-text-muted">
          {subtitle} · {t(lang, "lessons.done.part", { n: partIndex + 1, total: partsTotal })}
        </p>
      </div>

      <div className="grid w-full max-w-sm grid-cols-3 gap-3">
        <StatChip color="warning" label="XP" value={`+${xp}`} delay={0.2} reduce={reduce} />
        <StatChip color="success" label={t(lang, "lessons.done.accuracy")} value={`${accuracy}%`} delay={0.3} reduce={reduce} />
        <StatChip color="primary" label={t(lang, "lessons.done.time")} value={`${mm}:${ss}`} delay={0.4} reduce={reduce} />
      </div>

      <div className="mt-2 w-full max-w-sm space-y-2">
        {hasNext ? (
          <>
            <Button3D className="w-full" onClick={onNextPart}>{t(lang, "lessons.done.nextPart")}</Button3D>
            <Button3D variant="ghost" className="w-full" onClick={onBackToPath}>{t(lang, "lessons.done.backToPath")}</Button3D>
          </>
        ) : (
          <Button3D className="w-full" onClick={onBackToPath}>{t(lang, "lessons.done.backToPath")}</Button3D>
        )}
      </div>
    </div>
  );
}

function StatChip({
  color,
  label,
  value,
  delay,
  reduce,
}: {
  color: "warning" | "success" | "primary";
  label: string;
  value: string;
  delay: number;
  reduce: boolean | null;
}) {
  const ring = { warning: "border-warning text-warning", success: "border-success text-success", primary: "border-primary text-primary" }[color];
  return (
    <motion.div
      initial={reduce ? false : { scale: 0.6, opacity: 0 }}
      animate={{ scale: 1, opacity: 1 }}
      transition={{ type: "spring", stiffness: 300, damping: 18, delay }}
      className={`rounded-2xl border-2 border-b-4 bg-surface px-2 py-3 ${ring}`}
    >
      <div className="text-2xl font-extrabold">{value}</div>
      <div className="text-[0.7rem] font-semibold uppercase tracking-wide text-text-muted">{label}</div>
    </motion.div>
  );
}

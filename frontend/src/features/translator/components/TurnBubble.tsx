import { Volume2 } from "lucide-react";
import { motion } from "motion/react";

import type { TranslatorTurn } from "@/features/translator/model/types";
import { cn } from "@/shared/lib/cn";

export function TurnBubble({ turn, onReplay }: { turn: TranslatorTurn; onReplay: () => void }) {
  const jpTarget = turn.targetLang === "ja";
  const mine = turn.side === "user"; // "You" → translated into Japanese, right-aligned

  return (
    <motion.div
      initial={{ opacity: 0, y: 8, scale: 0.98 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      transition={{ type: "spring", stiffness: 380, damping: 28 }}
      className={cn(
        "relative max-w-[86%] px-4 py-2.5 shadow-card",
        mine
          ? "self-end rounded-2xl rounded-br-md bg-gradient-to-br from-primary to-voice text-cream"
          : "self-start rounded-2xl rounded-bl-md border border-border bg-surface text-text",
      )}
    >
      <p
        className={cn(
          "text-[0.7rem] font-bold uppercase tracking-wide",
          mine ? "text-cream/70" : "text-text-muted",
        )}
      >
        {mine ? "You" : "相手"}
      </p>
      <p
        className={cn("mt-0.5 text-[0.95rem]", mine ? "text-cream/80" : "text-text-muted")}
        lang={turn.sourceLang}
      >
        {turn.sourceText}
      </p>
      <p
        className={cn("mt-1 text-[1.6rem] font-bold leading-snug", jpTarget && "font-jp")}
        lang={turn.targetLang}
      >
        {turn.translatedText}
      </p>
      {turn.romaji && (
        <p className={cn("mt-1 text-sm", mine ? "text-cream/70" : "text-text-muted")}>
          {turn.romaji}
        </p>
      )}
      <button
        type="button"
        onClick={onReplay}
        aria-label="Play again"
        className={cn(
          "mt-1.5 inline-flex items-center gap-1 rounded-full px-2 py-1 text-xs font-bold transition",
          mine ? "bg-cream/20 text-cream hover:bg-cream/30" : "bg-voice/10 text-voice hover:bg-voice/20",
        )}
      >
        <Volume2 className="size-4" aria-hidden />
      </button>
    </motion.div>
  );
}

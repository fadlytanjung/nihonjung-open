import { Mic } from "lucide-react";
import { motion } from "motion/react";

import type { Side } from "@/features/translator/model/types";
import { cn } from "@/shared/lib/cn";

interface TalkButtonProps {
  side: Side;
  label: string; // "Kamu" / "相手"
  sublabel: string; // "ID" / "日本語"
  active: boolean;
  listening: boolean;
  loading: boolean; // connecting — show the wave too
  disabled: boolean;
  onTalk: () => void;
  onStop: () => void;
}

// Distinct gradient per side — deliberately NOT the bubble colors (user bubble is blue→cyan).
const TONE: Record<Side, string> = {
  user: "from-[#8B5CF6] to-[#6D4DE6]", // violet
  counterpart: "from-[#FF8A3D] to-[#FFB020]", // warm amber
};

/** Animated audio-wave equalizer — fills the button while streaming. */
function WaveBars() {
  return (
    <div className="flex h-8 items-center justify-center gap-[4px]" aria-hidden>
      {[0, 1, 2, 3, 4, 5].map((i) => (
        <motion.span
          key={i}
          className="block w-[3px] rounded-full bg-cream"
          initial={{ height: 8 }}
          animate={{ height: [8, 30, 8] }}
          transition={{
            duration: 0.55 + (i % 3) * 0.12,
            repeat: Infinity,
            ease: "easeInOut",
            delay: i * 0.08,
          }}
        />
      ))}
    </div>
  );
}

export function TalkButton({
  side,
  label,
  sublabel,
  active,
  listening,
  loading,
  disabled,
  onTalk,
  onStop,
}: TalkButtonProps) {
  const streaming = loading || listening;
  return (
    <motion.button
      type="button"
      aria-pressed={active}
      aria-busy={loading}
      disabled={disabled}
      onClick={active ? onStop : onTalk}
      animate={listening ? { scale: [1, 1.03, 1] } : { scale: 1 }}
      transition={listening ? { duration: 1, repeat: Infinity, ease: "easeInOut" } : { duration: 0.15 }}
      className={cn(
        "relative flex min-h-[5.25rem] flex-1 flex-col items-center justify-center gap-1.5",
        "overflow-hidden rounded-2xl px-3 py-3.5 bg-gradient-to-br text-cream shadow-card",
        "transition active:translate-y-0.5",
        TONE[side], // tap color never changes
        disabled && !streaming && "opacity-40 grayscale",
      )}
    >
      {streaming ? (
        <WaveBars />
      ) : (
        <>
          <span className="grid size-9 place-items-center rounded-full bg-cream/20 backdrop-blur-sm">
            <Mic className="size-5" aria-hidden />
          </span>
          <span className={cn("text-base font-extrabold leading-none", side === "counterpart" && "font-jp")}>
            {label}
          </span>
          <span className="text-[0.7rem] font-bold text-cream/85">{sublabel}</span>
        </>
      )}
    </motion.button>
  );
}

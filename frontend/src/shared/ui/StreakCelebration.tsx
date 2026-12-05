import { useEffect } from "react";
import { Flame } from "lucide-react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";

import { feedbackStreak, feedbackTap } from "@/shared/lib/feedback";
import { Button3D } from "@/shared/ui/Button3D";

interface StreakCelebrationProps {
  open: boolean;
  streak: number;
  title: string;
  subtitle: string;
  daysLabel: string;
  cta: string;
  onClose: () => void;
}

const PARTICLE_COLORS = ["#FF9D00", "#FF4D9D", "#3D7BFF", "#FFD83D", "#1FC8E6"];

/** Radiating ember burst from the flame. */
function Burst() {
  return (
    <div className="pointer-events-none absolute inset-0 overflow-hidden" aria-hidden>
      {Array.from({ length: 28 }).map((_, i) => {
        const angle = (i / 28) * Math.PI * 2;
        const dist = 100 + ((i * 37) % 90);
        return (
          <motion.span
            key={i}
            className="absolute left-1/2 top-[38%] size-2 rounded-full"
            style={{ background: PARTICLE_COLORS[i % PARTICLE_COLORS.length] }}
            initial={{ x: 0, y: 0, opacity: 1, scale: 1 }}
            animate={{ x: Math.cos(angle) * dist, y: Math.sin(angle) * dist, opacity: 0, scale: 0.2 }}
            transition={{ duration: 0.95 + (i % 5) * 0.1, ease: "easeOut" }}
          />
        );
      })}
    </div>
  );
}

/** Duolingo-style "streak updated" — fire flicker, count pop, ember burst + SFX. */
export function StreakCelebration({
  open,
  streak,
  title,
  subtitle,
  daysLabel,
  cta,
  onClose,
}: StreakCelebrationProps) {
  const reduce = useReducedMotion();

  useEffect(() => {
    if (open) feedbackStreak();
  }, [open]);

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          onClick={onClose}
          role="dialog"
          aria-modal="true"
        >
          {/* warm screen flash — mirror-realm camera.flash */}
          {!reduce && (
            <motion.div
              className="pointer-events-none absolute inset-0 bg-[#FF9D00]/20"
              initial={{ opacity: 0.85 }}
              animate={{ opacity: 0 }}
              transition={{ duration: 0.7 }}
              aria-hidden
            />
          )}
          <motion.div
            className="relative w-full max-w-xs overflow-hidden rounded-3xl border border-border bg-surface p-6 text-center shadow-card"
            initial={{ scale: 0.75, y: 24, rotate: -4 }}
            animate={{ scale: 1, y: 0, rotate: 0 }}
            exit={{ scale: 0.9, opacity: 0 }}
            transition={{ type: "spring", stiffness: 300, damping: 22 }}
            onClick={(e) => e.stopPropagation()}
          >
            <Burst />
            <div className="relative">
              <motion.div
                className="relative mx-auto grid size-24 place-items-center"
                initial={{ scale: 0.2, rotate: -24 }}
                animate={
                  reduce
                    ? { scale: 1, rotate: 0 }
                    : { scale: [0.2, 1.15, 1], rotate: [-24, 6, 0] }
                }
                transition={{ type: "spring", stiffness: 240, damping: 12, delay: 0.08 }}
              >
                <motion.span
                  className="absolute size-20 rounded-full bg-[#FF9D00]/35 blur-xl"
                  aria-hidden
                  animate={reduce ? undefined : { scale: [1, 1.2, 1], opacity: [0.5, 0.9, 0.5] }}
                  transition={{ repeat: Infinity, duration: 1.6, ease: "easeInOut" }}
                />
                <svg width="0" height="0" className="absolute">
                  <defs>
                    <linearGradient id="streak-fire" x1="0" y1="1" x2="0" y2="0">
                      <stop offset="0%" stopColor="#FF5A00" />
                      <stop offset="55%" stopColor="#FF9D00" />
                      <stop offset="100%" stopColor="#FFD83D" />
                    </linearGradient>
                  </defs>
                </svg>
                <motion.div
                  animate={reduce ? undefined : { y: [0, -3, 0], scale: [1, 1.06, 1] }}
                  transition={{ repeat: Infinity, duration: 0.9, ease: "easeInOut" }}
                >
                  <Flame
                    className="relative size-16 drop-shadow-[0_0_12px_#FF9D00]"
                    fill="url(#streak-fire)"
                    stroke="url(#streak-fire)"
                    strokeWidth={1.5}
                    aria-hidden
                  />
                </motion.div>
              </motion.div>

              <motion.p
                className="mt-1 font-display text-6xl font-extrabold tabular-nums text-[#F57600]"
                initial={{ scale: 0.3, opacity: 0 }}
                animate={{ scale: [0.3, 1.18, 1], opacity: 1 }}
                transition={{ type: "spring", stiffness: 280, damping: 14, delay: 0.22 }}
              >
                {streak}
              </motion.p>
              <p className="text-xs font-bold uppercase tracking-widest text-text-muted">{daysLabel}</p>

              <motion.h2
                className="mt-3 font-display text-xl font-extrabold text-text"
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ delay: 0.35 }}
              >
                {title}
              </motion.h2>
              <motion.p
                className="mt-1 text-sm text-text-muted"
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                transition={{ delay: 0.42 }}
              >
                {subtitle}
              </motion.p>

              <Button3D variant="accent" className="mt-6 w-full" onClick={() => { feedbackTap(); onClose(); }}>
                {cta}
              </Button3D>
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

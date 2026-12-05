import { useEffect, useRef, useState } from "react";
import { motion, useReducedMotion } from "motion/react";
import { Zap } from "lucide-react";

import { cn } from "@/shared/lib/cn";

interface ProgressBurstBarProps {
  /** 0–1 fill ratio */
  progress: number;
  className?: string;
  /** Tailwind height class — default h-4 */
  size?: "sm" | "md";
}

/** Duolingo-style progress: springy fill + lightning burst when the bar advances. */
export function ProgressBurstBar({ progress, className, size = "md" }: ProgressBurstBarProps) {
  const reduce = useReducedMotion();
  const prev = useRef(progress);
  const [burst, setBurst] = useState(false);

  useEffect(() => {
    if (progress > prev.current + 0.001) {
      setBurst(true);
      const id = window.setTimeout(() => setBurst(false), 520);
      prev.current = progress;
      return () => window.clearTimeout(id);
    }
    prev.current = progress;
  }, [progress]);

  const pct = `${Math.min(Math.max(progress, 0), 1) * 100}%`;
  const h = size === "sm" ? "h-2.5" : "h-4";

  return (
    <div className={cn("relative overflow-visible rounded-full bg-surface-2", h, className)}>
      <motion.div
        className="absolute inset-y-0 left-0 rounded-full bg-success"
        initial={false}
        animate={{ width: pct }}
        transition={reduce ? { duration: 0 } : { type: "spring", stiffness: 420, damping: 32 }}
      />
      <motion.div
        className="pointer-events-none absolute inset-y-0 left-0 rounded-full bg-success/40 blur-sm"
        initial={false}
        animate={{ width: pct }}
        transition={reduce ? { duration: 0 } : { type: "spring", stiffness: 420, damping: 32 }}
        aria-hidden
      />
      {!reduce && (
        <motion.div
          className="pointer-events-none absolute top-1/2 z-10 -translate-y-1/2"
          style={{ left: `calc(${pct} - 10px)` }}
          initial={false}
          animate={
            burst
              ? { opacity: [0, 1, 1, 0], scale: [0.5, 1.35, 1.1, 0.6], rotate: [-12, 8, 0] }
              : { opacity: 0, scale: 0.8 }
          }
          transition={{ duration: 0.48, ease: "easeOut" }}
          aria-hidden
        >
          <Zap
            className={cn(
              "fill-warning text-warning drop-shadow-[0_0_6px_rgb(var(--color-warning))]",
              size === "sm" ? "size-3.5" : "size-5",
            )}
          />
        </motion.div>
      )}
      {burst && !reduce && (
        <motion.div
          className="pointer-events-none absolute inset-0 overflow-hidden rounded-full"
          initial={{ opacity: 0 }}
          animate={{ opacity: [0, 0.85, 0] }}
          transition={{ duration: 0.45 }}
          aria-hidden
        >
          <div
            className="absolute inset-y-0 left-0 bg-gradient-to-r from-transparent via-white/50 to-transparent"
            style={{ width: pct }}
          />
        </motion.div>
      )}
    </div>
  );
}

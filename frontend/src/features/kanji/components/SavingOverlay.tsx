import { AnimatePresence, motion } from "motion/react";

interface SavingOverlayProps {
  show: boolean;
  tone: "correct" | "wrong" | "idle";
}

const FILL = {
  correct: "from-success/20 to-success/5",
  wrong:   "from-error/20 to-error/5",
  idle:    "from-voice/20 to-voice/5",
};

const RING_COLOR: Record<SavingOverlayProps["tone"], string> = {
  correct: "var(--success)",
  wrong:   "var(--alert)",
  idle:    "var(--voice)",
};

/**
 * Full-card frosted overlay while the review POST is in flight (~400-700ms). A translucent
 * gradient fill + bottom progress bar sweep up; a ring pulses in the outcome color; AnimatePresence
 * fades it out cleanly on unmount. Reduced-motion: static frosted rectangle, no animation.
 */
export function SavingOverlay({ show, tone }: SavingOverlayProps) {
  return (
    <AnimatePresence>
      {show && (
        <motion.div
          key="saving"
          role="status"
          aria-label="Saving…"
          className={`absolute inset-0 z-20 overflow-hidden rounded-[inherit] bg-gradient-to-t ${FILL[tone]} backdrop-blur-[2px]`}
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0, transition: { duration: 0.16 } }}
          transition={{ duration: 0.12 }}
        >
          {/* sweeping progress bar along the bottom edge */}
          <motion.div
            className="absolute bottom-0 left-0 right-0 h-[3px]"
            style={{ background: RING_COLOR[tone] }}
            initial={{ scaleX: 0, transformOrigin: "left" }}
            animate={{ scaleX: 1 }}
            transition={{ duration: 0.55, ease: [0.25, 1, 0.5, 1] }}
          />
          {/* center ring pulse — one breath of energy */}
          <div className="absolute inset-0 flex items-center justify-center">
            <motion.span
              className="block rounded-full"
              style={{ width: 40, height: 40, background: RING_COLOR[tone] }}
              initial={{ scale: 0.6, opacity: 0.3 }}
              animate={{ scale: [0.6, 2.4, 2.4], opacity: [0.3, 0.12, 0] }}
              transition={{ duration: 0.7, ease: "easeOut", times: [0, 0.7, 1] }}
            />
          </div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

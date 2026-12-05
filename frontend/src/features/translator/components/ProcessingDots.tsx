import { motion } from "motion/react";

/**
 * Button-style "thinking" loader: three mini 2D buttons that press down in sequence — the same
 * tactile language as the design-system 3D button (not the kanji sakura loader).
 */
export function ProcessingDots({ label }: { label?: string }) {
  return (
    <div role="status" aria-label={label ?? "Translating"} className="flex items-center justify-center gap-1.5 py-2">
      {[0, 1, 2].map((i) => (
        <motion.span
          key={i}
          className="size-2.5 rounded-full bg-voice shadow-[0_2px_0_var(--voice-2)]"
          animate={{ y: [0, 2, 0], opacity: [0.5, 1, 0.5] }}
          transition={{ duration: 0.6, repeat: Infinity, delay: i * 0.12, ease: "easeInOut" }}
        />
      ))}
    </div>
  );
}

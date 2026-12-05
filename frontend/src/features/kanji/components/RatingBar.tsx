import { motion } from "motion/react";

import type { FsrsRating } from "@/entities/card/types";
import { RATING_INTERVAL_HINT, RATING_LABELS } from "@/features/kanji/model/types";

const RATINGS: { r: FsrsRating; variant: "accent" | "voice" | "success" | "primary" }[] = [
  { r: 1, variant: "accent" },   // again  - sakura pink
  { r: 2, variant: "voice" },    // hard   - sky
  { r: 3, variant: "success" },  // good   - teal
  { r: 4, variant: "primary" },  // easy   - indigo
];

interface RatingBarProps {
  onRate: (r: FsrsRating) => void;
  disabled?: boolean;
}

export function RatingBar({ onRate, disabled }: RatingBarProps) {
  return (
    <div className="grid grid-cols-4 gap-2">
      {RATINGS.map(({ r, variant }, i) => (
        <motion.div
          key={r}
          className="flex flex-col items-center gap-1"
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ delay: i * 0.055, type: "spring", stiffness: 420, damping: 28 }}
        >
          <motion.button
            type="button"
            className={`btn3d btn3d--${variant} !px-2 !py-3 !text-[0.6875rem] w-full`}
            disabled={disabled}
            onClick={() => !disabled && onRate(r)}
            whileTap={disabled ? undefined : { scale: 0.88, y: 2 }}
            transition={{ type: "spring", stiffness: 600, damping: 20 }}
          >
            {RATING_LABELS[r]}
          </motion.button>
          <span className="text-[0.6875rem] text-text-muted">{RATING_INTERVAL_HINT[r]}</span>
        </motion.div>
      ))}
    </div>
  );
}

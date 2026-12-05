import { motion, useReducedMotion } from "motion/react";

interface KanjiCardProps {
  flipped: boolean;
  front: React.ReactNode;
  back: React.ReactNode;
}

export function KanjiCard({ flipped, front, back }: KanjiCardProps) {
  const reduceMotion = useReducedMotion();

  if (reduceMotion) {
    return (
      <div className="relative min-h-[280px]">
        {!flipped ? front : back}
      </div>
    );
  }

  return (
    <div className="relative min-h-[280px] [perspective:1200px]">
      <motion.div
        className="relative w-full [transform-style:preserve-3d]"
        animate={{ rotateY: flipped ? 180 : 0 }}
        transition={{ type: "spring", stiffness: 280, damping: 30 }}
      >
        <div className="[backface-visibility:hidden]">{front}</div>
        <div className="absolute inset-0 [transform:rotateY(180deg)] [backface-visibility:hidden]">
          {back}
        </div>
      </motion.div>
    </div>
  );
}

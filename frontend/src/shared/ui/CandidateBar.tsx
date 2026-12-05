import type { ImeCandidate } from "@/shared/lib/ime";
import { cn } from "@/shared/lib/cn";

interface CandidateBarProps {
  candidates: ImeCandidate[];
  onPick: (candidate: ImeCandidate) => void;
  label: string;
  disabled?: boolean;
  className?: string;
}

/**
 * The strip above a kana field that offers katakana and kanji for what was just typed
 * (spec 003). It keeps its height (48px) when empty so the field below never jumps, and scrolls
 * sideways rather than wrapping. `onMouseDown` is prevented so a tap does not take focus —
 * and the on-screen keyboard — away from the field.
 */
export function CandidateBar({ candidates, onPick, label, disabled, className }: CandidateBarProps) {
  return (
    <div
      role="group"
      aria-label={label}
      className={cn(
        // 48px tall with 36px chips: a sideways-scrolling box also clips vertically, so the chips
        // must fit inside it with room for their border and press animation.
        "flex h-12 items-center gap-2 overflow-x-auto overscroll-x-contain px-1 [scrollbar-width:none]",
        className,
      )}
    >
      {candidates.map((c) => (
        <button
          key={`${c.surface}-${c.replace}`}
          type="button"
          lang="ja"
          disabled={disabled}
          onMouseDown={(e) => e.preventDefault()}
          onClick={() => onPick(c)}
          className="jp inline-flex h-9 shrink-0 items-center rounded-full border border-border bg-surface px-3.5 text-base font-semibold leading-none text-text transition-colors hover:border-primary hover:bg-primary/10 active:scale-95 disabled:opacity-50 motion-reduce:transition-none motion-reduce:active:scale-100"
        >
          {c.surface}
        </button>
      ))}
    </div>
  );
}

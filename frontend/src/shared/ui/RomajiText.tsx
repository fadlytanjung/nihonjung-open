import { cn } from "@/shared/lib/cn";

interface RomajiTextProps {
  ja: string;
  /** Server-authored, spaced Hepburn romaji (backend/docs/31 §7.5). Shown under the JA when given. */
  romaji?: string | null;
  /** Hide the romaji line (global learner toggle / listening tasks). */
  showRomaji?: boolean;
  className?: string;
  jaClassName?: string;
}

/**
 * Renders Japanese (`lang="ja"`) with an optional spaced-romaji helper line beneath it. A true
 * `FuriganaText` (per-token ruby) is a later nice-to-have; for now JA + romaji is the contract
 * (FE 32). Explanations always include romaji regardless of the toggle.
 */
export function RomajiText({ ja, romaji, showRomaji = true, className, jaClassName }: RomajiTextProps) {
  return (
    <span className={cn("inline-flex flex-col items-center", className)}>
      <span lang="ja" className={jaClassName}>
        {ja}
      </span>
      {showRomaji && romaji ? (
        <span className="text-sm text-text-muted">{romaji}</span>
      ) : null}
    </span>
  );
}

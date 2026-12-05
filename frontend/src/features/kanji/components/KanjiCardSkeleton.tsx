import { Card } from "@/shared/ui/Card";
import { cn } from "@/shared/lib/cn";

/** A shimmer placeholder block. Honors reduced-motion (no pulse) per the a11y rule. */
function Block({ className }: { className?: string }) {
  return (
    <div className={cn("animate-pulse rounded-md bg-surface-2 motion-reduce:animate-none", className)} aria-hidden />
  );
}

/**
 * Loading state for the kanji deck — the **same card silhouette** the learner is about to see
 * (matches `CardFront`'s frame: `min-h-[280px]`, header row, big centred glyph, action bar), with
 * shimmer placeholders. Swaps to the real card with no layout shift. Replaces the old spinning
 * sakura ring (doc 30).
 */
export function KanjiCardSkeleton() {
  return (
    <div className="py-4" role="status" aria-label="Loading">
      <Card
        elevated
        padding="lg"
        className="flex min-h-[280px] flex-col items-center justify-between text-center"
      >
        {/* header row: progress + "reading + meaning?" label */}
        <div className="flex w-full items-center justify-between">
          <Block className="h-4 w-10" />
          <Block className="h-4 w-32" />
        </div>

        {/* the big glyph + reading lines */}
        <div className="flex flex-col items-center gap-3 py-4">
          <Block className="size-28 rounded-2xl" />
          <Block className="h-4 w-40" />
          <Block className="h-3 w-24" />
        </div>

        {/* action bar (show-answer / rating row) */}
        <Block className="h-12 w-full rounded-xl" />
      </Card>
    </div>
  );
}

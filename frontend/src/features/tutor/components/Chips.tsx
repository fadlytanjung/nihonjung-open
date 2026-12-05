import { useEffect, useState } from "react";

import type { Correction, Pace, Scaffold } from "@/features/tutor/model/types";

/** The signature "if you wanted to say X → say Y" hint. Distinct, never read aloud. */
export function ScaffoldChip({ scaffold, wantLabel }: { scaffold: Scaffold; wantLabel: string }) {
  return (
    <div className="mx-auto flex max-w-full flex-col items-center gap-0.5 rounded-2xl bg-primary/10 px-4 py-2 text-center">
      <span className="text-xs font-semibold text-primary">💡 {wantLabel}</span>
      <span className="text-lg font-bold text-text" lang="ja">
        {scaffold.sayJa}
      </span>
      <span className="text-xs text-text-muted">{scaffold.romaji}</span>
    </div>
  );
}

/** A gentle recast — never red, never "wrong". Stays visible until the learner's next utterance
 * clears it (the hook drops it on `learner_final`), so they can read it while forming their reply. */
export function CorrectionToast({ correction }: { correction: Correction }) {
  return (
    <div
      role="status"
      className="mx-auto flex max-w-full flex-col gap-0.5 rounded-2xl border border-border bg-surface px-4 py-2 text-sm shadow-sm"
    >
      <span className="flex flex-wrap items-center justify-center gap-2">
        <span className="text-text-muted line-through" lang="ja">
          {correction.original}
        </span>
        <span aria-hidden>→</span>
        <span className="font-bold text-text" lang="ja">
          {correction.fixed}
        </span>
      </span>
      {correction.note && <span className="text-center text-xs text-text-muted">{correction.note}</span>}
    </div>
  );
}

/** "Adjusting to you" felt cue — slower/faster, NEVER a level/band name. Auto-dismisses. */
export function PaceToast({
  pace,
  slowerLabel,
  fasterLabel,
}: {
  pace: Pace;
  slowerLabel: string;
  fasterLabel: string;
}) {
  const [show, setShow] = useState(true);
  useEffect(() => {
    const id = window.setTimeout(() => setShow(false), 3000);
    return () => window.clearTimeout(id);
  }, []);
  if (!show) return null;
  return (
    <div
      role="status"
      className="mx-auto w-fit rounded-full bg-surface-2 px-3 py-1 text-xs font-semibold text-text-muted"
    >
      {pace === "slower" ? slowerLabel : fasterLabel}
    </div>
  );
}

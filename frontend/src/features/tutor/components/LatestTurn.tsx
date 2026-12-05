import { CorrectionToast, ScaffoldChip } from "@/features/tutor/components/Chips";
import type { Correction, Scaffold, TutorTurn } from "@/features/tutor/model/types";

interface LatestTurnProps {
  /** The tutor's reply while it is still streaming in. */
  live: { turnId: string; text: string } | null;
  /** The most recent finished tutor line (shown once streaming ends). */
  tutorTurn: TutorTurn | null;
  scaffold: Scaffold | null;
  correction: { value: Correction; n: number } | null;
  emptyHint: string;
  tutorLabel: string;
  wantLabel: (phrase: string) => string;
}

/**
 * The single-turn stage (FE 35 §5): only the LATEST tutor line is shown — big and centered — with
 * romaji + English, plus the current correction/scaffold cards. No scrollable history (it lives in
 * the recap + the persisted transcript); this keeps a live voice turn focused and removes the
 * scroll/select interaction entirely.
 */
export function LatestTurn({
  live,
  tutorTurn,
  scaffold,
  correction,
  emptyHint,
  tutorLabel,
  wantLabel,
}: LatestTurnProps) {
  const streaming = !!live?.text;
  const text = streaming ? live.text : (tutorTurn?.text ?? "");
  const romaji = streaming ? null : (tutorTurn?.romaji ?? null);
  const en = streaming ? null : (tutorTurn?.replyEn ?? null);
  const blank = !text && !correction && !scaffold;

  return (
    // justify-start + overflow-y-auto: correction card always visible at top; long turns scroll
    // down to show the scaffold chip. Previously justify-center+overflow-hidden clipped the top
    // (correction) on iPhone when correction+text+scaffold exceeded the available height.
    <div className="flex flex-1 flex-col items-center justify-start gap-4 overflow-y-auto px-4 py-4 text-center">
      {blank ? (
        <p className="mt-auto text-sm text-text-muted self-center">{emptyHint}</p>
      ) : (
        <>
          {correction && <CorrectionToast key={correction.n} correction={correction.value} />}
          {text && (
            <div className="max-w-full">
              <span className="text-[0.625rem] font-semibold uppercase tracking-wide text-text-muted">
                {tutorLabel}
              </span>
              <p className="mt-1 text-xl font-bold leading-relaxed text-text" lang="ja">
                {text}
                {streaming && (
                  <span
                    className="ml-0.5 inline-block motion-safe:animate-pulse motion-reduce:hidden"
                    aria-hidden
                  >
                    ▍
                  </span>
                )}
              </p>
              {romaji && <p className="mt-1.5 text-sm text-text-muted">{romaji}</p>}
              {en && <p className="mt-1 text-sm italic text-text-muted">{en}</p>}
            </div>
          )}
          {scaffold && <ScaffoldChip scaffold={scaffold} wantLabel={wantLabel(scaffold.want)} />}
        </>
      )}
    </div>
  );
}

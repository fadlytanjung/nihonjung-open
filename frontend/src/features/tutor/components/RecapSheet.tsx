import { Button3D } from "@/shared/ui/Button3D";
import { Sheet } from "@/shared/ui/Sheet";
import type { Recap } from "@/features/tutor/model/types";

interface RecapSheetProps {
  recap: Recap;
  open: boolean;
  onClose: () => void;
  title: string;
  minutesLabel: string;
  winsLabel: string;
  improveLabel: string;
  tipLabel: string;
  fixesLabel: string;
  doneLabel: string;
}

/** End-of-session wins, what to work on next, the top recasts, and one takeaway tip to practice.
 * An encouraging evaluation (doc 47 §recap) — never a grade. */
export function RecapSheet({
  recap,
  open,
  onClose,
  title,
  minutesLabel,
  winsLabel,
  improveLabel,
  tipLabel,
  fixesLabel,
  doneLabel,
}: RecapSheetProps) {
  return (
    <Sheet open={open} onClose={onClose} title={title}>
      <div className="space-y-4 pb-2">
        <p className="text-sm text-text-muted">{minutesLabel}</p>

        {recap.wins.length > 0 && (
          <div>
            <h3 className="mb-1.5 text-sm font-bold text-text">{winsLabel}</h3>
            <ul className="space-y-1">
              {recap.wins.map((w, i) => (
                <li key={i} className="flex items-start gap-2 text-sm text-text">
                  <span aria-hidden>✅</span>
                  <span>{w}</span>
                </li>
              ))}
            </ul>
          </div>
        )}

        {recap.improve.length > 0 && (
          <div>
            <h3 className="mb-1.5 text-sm font-bold text-text">{improveLabel}</h3>
            <ul className="space-y-1">
              {recap.improve.map((w, i) => (
                <li key={i} className="flex items-start gap-2 text-sm text-text">
                  <span aria-hidden>🎯</span>
                  <span>{w}</span>
                </li>
              ))}
            </ul>
          </div>
        )}

        {recap.corrections.length > 0 && (
          <div>
            <h3 className="mb-1.5 text-sm font-bold text-text">{fixesLabel}</h3>
            <ul className="space-y-1.5">
              {recap.corrections.map((c, i) => (
                <li key={i} className="text-sm" lang="ja">
                  <span className="text-text-muted line-through">{c.original}</span>{" "}
                  <span aria-hidden>→</span>{" "}
                  <span className="font-semibold text-text">{c.fixed}</span>
                </li>
              ))}
            </ul>
          </div>
        )}

        {recap.tip && (
          <div className="rounded-2xl bg-primary/10 p-3">
            <h3 className="mb-1 text-sm font-bold text-primary">{tipLabel}</h3>
            <p className="text-sm text-text" lang="ja">
              {recap.tip}
            </p>
          </div>
        )}

        <Button3D variant="primary" className="w-full" onClick={onClose}>
          {doneLabel}
        </Button3D>
      </div>
    </Sheet>
  );
}

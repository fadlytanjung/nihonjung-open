import { X } from "lucide-react";

import { Card } from "@/shared/ui/Card";
import { cn } from "@/shared/lib/cn";

interface PageIntroProps {
  icon?: React.ReactNode;
  title: string;
  description: string;
  /** Dismiss handler. When provided, a close button is shown; the parent controls visibility
   *  (typically via `useOnboardingStep`, which persists the dismissal server-side). Omit for a
   *  permanent, non-dismissible banner. */
  onClose?: () => void;
  className?: string;
}

/**
 * A friendly one-line "what you can do here" banner shown at the top of a feature page. Purely
 * presentational + controlled: visibility and dismissal-persistence are owned by the parent (see
 * `useOnboardingStep`), so the same banner can be remembered per-account across devices rather than
 * per-device in localStorage.
 */
export function PageIntro({ icon, title, description, onClose, className }: PageIntroProps) {
  return (
    <Card padding="md" className={cn("relative flex items-start gap-3 bg-primary/5", className)}>
      {icon && (
        <span className="grid size-9 shrink-0 place-items-center rounded-xl bg-primary/10 text-primary" aria-hidden>
          {icon}
        </span>
      )}
      <div className="min-w-0 flex-1">
        <p className="font-display text-sm font-extrabold text-text">{title}</p>
        <p className="mt-0.5 text-sm leading-snug text-text-muted">{description}</p>
      </div>
      {onClose && (
        <button
          type="button"
          onClick={onClose}
          aria-label="Dismiss"
          className="-mr-1 -mt-1 grid size-7 shrink-0 place-items-center rounded-full text-text-muted
                     hover:bg-surface-2 hover:text-text focus-visible:outline-2 focus-visible:outline-brand"
        >
          <X className="size-4" aria-hidden />
        </button>
      )}
    </Card>
  );
}

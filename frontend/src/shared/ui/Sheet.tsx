import { useEffect, useRef } from "react";
import { createPortal } from "react-dom";

import { cn } from "@/shared/lib/cn";

interface SheetProps {
  open: boolean;
  onClose: () => void;
  title?: string;
  /** Duolingo-style sheet: drag handle only, no title bar */
  hideHeader?: boolean;
  children: React.ReactNode;
  className?: string;
}

/** Mobile-first bottom sheet — not full screen; max ~85dvh inside the phone column. */
export function Sheet({ open, onClose, title, hideHeader, children, className }: SheetProps) {
  const panelRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = "";
    };
  }, [open, onClose]);

  if (!open) return null;

  return createPortal(
    <div className="fixed inset-0 z-50 flex items-end justify-center" role="presentation">
      <button
        type="button"
        className="absolute inset-0 bg-black/40 backdrop-blur-[2px]"
        aria-label="Close"
        onClick={onClose}
      />
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={title ? "sheet-title" : undefined}
        className={cn(
          "relative z-10 flex w-full max-w-[var(--app-max-width)] max-h-[min(52dvh,640px)]",
          "flex-col rounded-t-[var(--radius-xl)] border border-border bg-surface shadow-[var(--shadow-card)]",
          "animate-[sheet-up_0.25s_var(--ease-out)]",
          className,
        )}
      >
        <div className="mx-auto mt-2 h-1 w-10 shrink-0 rounded-full bg-border" aria-hidden />
        {title && !hideHeader && (
          <header className="shrink-0 border-b border-border px-4 py-3">
            <h2 id="sheet-title" className="font-display text-lg font-extrabold text-text">
              {title}
            </h2>
          </header>
        )}
        <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 py-4">{children}</div>
      </div>
    </div>,
    document.body,
  );
}

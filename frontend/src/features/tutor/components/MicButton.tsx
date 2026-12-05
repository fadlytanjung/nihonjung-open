import { Mic } from "lucide-react";

import { cn } from "@/shared/lib/cn";

interface MicButtonProps {
  recording: boolean;
  disabled?: boolean;
  onToggle: () => void;
  speakLabel: string; // a11y label when idle
  stopLabel: string;  // a11y label when recording
}

/** Tap-to-talk: tap to start recording, tap again to stop (the server's VAD also auto-stops on a
 *  pause). The mic is open ONLY while recording, so the tutor never hears its own voice. */
export function MicButton({ recording, disabled, onToggle, speakLabel, stopLabel }: MicButtonProps) {
  return (
    <button
      type="button"
      disabled={disabled}
      onClick={onToggle}
      aria-pressed={recording}
      aria-label={recording ? stopLabel : speakLabel}
      className={cn(
        "flex size-20 items-center justify-center rounded-[1.75rem] transition-transform",
        "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand",
        disabled
          ? "bg-surface-2 text-text-muted"
          : "bg-primary text-white shadow-sm active:scale-95",
        recording && "motion-safe:animate-pulse",
      )}
    >
      {recording ? (
        <span className="flex gap-1.5" aria-hidden>
          <span className="size-2 rounded-full bg-white/90" />
          <span className="size-2 rounded-full bg-white/90" />
          <span className="size-2 rounded-full bg-white/90" />
        </span>
      ) : (
        <Mic className="size-8" aria-hidden />
      )}
    </button>
  );
}

import { cn } from "@/shared/lib/cn";

interface SoundPlayButtonProps {
  active: boolean;
  disabled?: boolean;
  label: string;
  onClick: () => void;
}

/**
 * Speaker control. The speaker body never moves; while audio plays the two sound arcs
 * inside the icon pulse in sequence (inner → outer), so playback reads as sound coming
 * out of the speaker (doc 27 §7b). Reduced-motion keeps the arcs solid.
 */
export function SoundPlayButton({ active, disabled, label, onClick }: SoundPlayButtonProps) {
  return (
    <button
      type="button"
      aria-label={label}
      aria-pressed={active}
      disabled={disabled}
      className={cn(
        "relative flex size-10 shrink-0 items-center justify-center rounded-full border transition-colors",
        "hover:bg-surface-2 active:scale-95",
        disabled && "cursor-not-allowed opacity-40",
        active ? "border-voice/50 bg-voice/10 text-voice" : "border-border bg-surface text-text-muted",
      )}
      onClick={(e) => {
        e.stopPropagation();
        onClick();
      }}
    >
      <svg
        viewBox="0 0 24 24"
        className="size-5"
        fill="none"
        stroke="currentColor"
        strokeWidth={2}
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden
      >
        {/* speaker body — static */}
        <polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5" />
        {/* inner arc */}
        <path
          className="speaker-arc"
          d="M15.54 8.46a5 5 0 0 1 0 7.07"
          style={active ? { animation: "speaker-arc 0.9s ease-in-out infinite" } : undefined}
        />
        {/* outer arc — lags the inner one for an emanating feel */}
        <path
          className="speaker-arc"
          d="M19.07 4.93a10 10 0 0 1 0 14.14"
          style={
            active
              ? { animation: "speaker-arc 0.9s ease-in-out infinite", animationDelay: "0.18s" }
              : undefined
          }
        />
      </svg>
    </button>
  );
}

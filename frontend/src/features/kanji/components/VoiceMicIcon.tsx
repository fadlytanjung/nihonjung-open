import { cn } from "@/shared/lib/cn";

/**
 * Mic affordance for voice recall. Idle shows a centered mic glyph; while listening the mic is
 * hidden and replaced by an animated music-wave (equalizer bars). currentColor inherits the
 * button's icon color. Reduced-motion freezes the bars at a steady height.
 */
export function VoiceMicIcon({
  listening,
  processing,
  className,
}: {
  listening?: boolean;
  processing?: boolean;
  className?: string;
}) {
  if (listening) return <WaveBars className={className} />;
  if (processing) return <Spinner className={className} />;
  return (
    <svg
      viewBox="0 0 24 24"
      className={className}
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      <rect x="9" y="3" width="6" height="11" rx="3" />
      <path d="M5 11a7 7 0 0 0 14 0" />
      <line x1="12" y1="18" x2="12" y2="21" />
      <line x1="8" y1="21" x2="16" y2="21" />
    </svg>
  );
}

function Spinner({ className }: { className?: string }) {
  return (
    <span
      className={cn("block animate-spin rounded-full border-2 border-current border-t-transparent", className)}
      aria-hidden
    />
  );
}

function WaveBars({ className }: { className?: string }) {
  return (
    <span className={cn("flex items-center justify-center gap-[2px]", className)} aria-hidden>
      {[0, 1, 2, 3].map((i) => (
        <span
          key={i}
          className="eq-bar h-3/4 w-[3px] rounded-full bg-current"
          style={{
            transformOrigin: "center",
            animation: "eq-bar 0.8s ease-in-out infinite",
            animationDelay: `${i * 0.13}s`,
          }}
        />
      ))}
    </span>
  );
}

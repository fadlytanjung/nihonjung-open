/** Jun the Shiba — placeholder until Lottie mascot assets ship. */
export function MascotJun({ size = "lg" }: { size?: "sm" | "lg" }) {
  const dims = size === "lg" ? "size-28" : "size-16";
  return (
    <div className="flex flex-col items-center gap-1" aria-hidden>
      <div
        className={`${dims} flex items-center justify-center rounded-full
                    bg-bee/20 text-4xl ring-4 ring-bee/30`}
      >
        🐕
      </div>
      <span className="font-display text-xs font-bold text-text-muted">Jun</span>
    </div>
  );
}

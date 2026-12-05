import { cn } from "@/shared/lib/cn";

interface SpinnerProps {
  size?: "sm" | "md" | "lg";
  className?: string;
}

const sizes = { sm: "size-4 border-2", md: "size-8 border-[3px]", lg: "size-12 border-4" };

export function Spinner({ size = "md", className }: SpinnerProps) {
  return (
    <span
      role="status"
      aria-label="Loading"
      className={cn(
        "inline-block animate-spin rounded-full border-brand border-t-transparent",
        sizes[size],
        className,
      )}
    />
  );
}

export function FullScreenSpinner() {
  return (
    <div className="flex min-h-dvh items-center justify-center bg-bg-app">
      <Spinner size="lg" />
    </div>
  );
}

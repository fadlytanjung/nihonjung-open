import { cn } from "@/shared/lib/cn";

interface AuthShellProps {
  children: React.ReactNode;
  className?: string;
}

/** Full-screen centered column for login / request-access (no tab bar). */
export function AuthShell({ children, className }: AuthShellProps) {
  return (
    <div className="flex min-h-dvh justify-center bg-bg-app">
      <div
        className={cn(
          "relative flex w-full max-w-[var(--app-max-width)] min-h-dvh flex-col",
          "bg-bg px-6 py-10 sm:my-4 sm:min-h-[calc(100dvh-2rem)] sm:rounded-[var(--radius-xl)]",
          "sm:shadow-[var(--shadow-card)] sm:overflow-hidden",
          className,
        )}
      >
        {children}
      </div>
    </div>
  );
}

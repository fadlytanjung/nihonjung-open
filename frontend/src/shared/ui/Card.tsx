import { cn } from "@/shared/lib/cn";

interface CardProps {
  children: React.ReactNode;
  className?: string;
  elevated?: boolean;
  padding?: "none" | "sm" | "md" | "lg";
}

const paddings = {
  none: "",
  sm: "p-3",
  md: "p-4",
  lg: "p-6",
};

export function Card({ children, className, elevated = false, padding = "md" }: CardProps) {
  return (
    <div
      className={cn(
        "rounded-[var(--radius-lg)] border border-border bg-surface",
        elevated && "shadow-[var(--shadow-card)]",
        paddings[padding],
        className,
      )}
    >
      {children}
    </div>
  );
}

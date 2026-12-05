import { cva, type VariantProps } from "class-variance-authority";

import { cn } from "@/shared/lib/cn";
import { Spinner } from "@/shared/ui/Spinner";

const button = cva(
  "inline-flex items-center justify-center gap-2 rounded-md font-medium " +
    "transition-colors duration-[var(--dur-fast)] focus-visible:outline-2 " +
  "focus-visible:outline-primary focus-visible:outline-offset-2 " +
    "disabled:opacity-50 disabled:pointer-events-none",
  {
    variants: {
      variant: {
        primary: "bg-primary text-cream hover:opacity-90",
        ghost: "bg-transparent text-text hover:bg-surface-2",
        danger: "bg-error text-cream hover:opacity-90",
        accent: "bg-accent text-cream hover:opacity-90",
        voice: "bg-voice text-cream hover:opacity-90",
        success: "bg-success text-cream hover:opacity-90",
      },
      size: {
        sm: "h-9 px-3 text-sm",
        md: "h-11 px-4",
        lg: "h-14 px-6 text-lg w-full",
      },
    },
    defaultVariants: { variant: "primary", size: "md" },
  },
);

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>, VariantProps<typeof button> {
  loading?: boolean;
}

export function Button({ variant, size, loading, className, children, disabled, ...rest }: ButtonProps) {
  return (
    <button
      className={cn(button({ variant, size }), className)}
      aria-busy={loading}
      disabled={disabled || loading}
      {...rest}
    >
      {loading && <Spinner size="sm" />}
      {children}
    </button>
  );
}

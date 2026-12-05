import { cn } from "@/shared/lib/cn";

export interface Button3DProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "accent" | "voice" | "success" | "ghost";
}

export function Button3D({ variant = "primary", className, children, ...rest }: Button3DProps) {
  return (
    <button
      type="button"
      className={cn("btn3d", variant !== "primary" && `btn3d--${variant}`, className)}
      {...rest}
    >
      {children}
    </button>
  );
}

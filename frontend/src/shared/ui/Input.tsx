import { forwardRef } from "react";

import { cn } from "@/shared/lib/cn";

/** Standard dashboard control height (40px) + styling — used everywhere in admin. */
export const inputClass =
  "h-10 w-full rounded-lg border border-border bg-surface px-3 text-sm text-text " +
  "placeholder:text-text-muted transition-colors focus-visible:outline-2 " +
  "focus-visible:outline-primary focus-visible:outline-offset-1 disabled:opacity-50";

export const Input = forwardRef<HTMLInputElement, React.InputHTMLAttributes<HTMLInputElement>>(
  function Input({ className, ...rest }, ref) {
    return <input ref={ref} className={cn(inputClass, className)} {...rest} />;
  },
);

/** Strip non-digits as the user types — our convention instead of `type="number"`. */
export const onlyDigits: React.FormEventHandler<HTMLInputElement> = (e) => {
  e.currentTarget.value = e.currentTarget.value.replace(/[^0-9]/g, "");
};

/** react-hook-form `setValueAs` for digit fields → number | undefined (empty). */
export const toNumber = (v: string): number | undefined =>
  v === "" || v == null ? undefined : Number(String(v).replace(/[^0-9]/g, ""));

export function Field({
  label, error, hint, children,
}: {
  label: string; error?: string; hint?: string; children: React.ReactNode;
}) {
  return (
    <label className="flex flex-col gap-1">
      <span className="text-xs font-semibold text-text-muted">{label}</span>
      {children}
      {hint && !error && <span className="text-xs text-text-muted">{hint}</span>}
      {error && <span className="text-xs text-error">{error}</span>}
    </label>
  );
}

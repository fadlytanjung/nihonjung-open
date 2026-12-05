import type { ReactNode } from "react";
import { motion } from "motion/react";

import { cn } from "@/shared/lib/cn";

export type TileState = "neutral" | "matched" | "active" | "wrong";

export interface TokenTileProps {
  ja: string;
  romaji?: string | null;
  state?: TileState;
  size?: "md" | "lg";
  /** Render as a card (border/shadow, for bank/pairing) vs inline (for a sentence row). */
  card?: boolean;
  onClick?: () => void;
  disabled?: boolean;
}

const STATE = {
  neutral: "text-text",
  matched: "text-success",
  active: "text-primary",
  wrong: "text-error",
} as const;

/** One Japanese token rendered as `[ JA / romaji ]` (Duolingo tile). The romaji line is reserved
 * even when empty so a row of tiles keeps a constant baseline. Animates to green when `matched`. */
export function TokenTile({ ja, romaji, state = "neutral", size = "lg", card, onClick, disabled }: TokenTileProps) {
  const jaSize = size === "lg" ? "text-3xl" : "text-xl";
  const body = (
    <span className="flex flex-col items-center leading-tight">
      <span className={cn("mb-0.5 h-4 text-xs", romaji ? STATE[state] : "opacity-0")}>{romaji || "·"}</span>
      <span lang="ja" className={cn(jaSize, "font-bold transition-colors", STATE[state])}>{ja}</span>
    </span>
  );
  const cardCls = cn(
    "select-none rounded-2xl border-2 border-b-4 px-4 py-2.5 transition-colors",
    state === "matched" ? "border-success bg-success/10" : state === "active" ? "border-primary bg-primary/10" : state === "wrong" ? "border-error bg-error/10" : "border-border bg-surface",
  );
  if (!card) return body;
  return (
    <motion.button
      type="button"
      disabled={disabled}
      onClick={onClick}
      animate={state === "matched" ? { scale: [1, 1.1, 1] } : state === "wrong" ? { x: [0, -6, 6, -4, 0] } : {}}
      transition={{ duration: 0.35 }}
      className={cn(cardCls, "disabled:opacity-40")}
    >
      {body}
    </motion.button>
  );
}

/** A read-only row of token tiles for a JA sentence (speak / fill_blank context), with per-token
 * `states`. `children` lets a caller inject an input at the blank slot. */
export function TokenRow({
  tokens,
  romaji,
  states,
  size = "lg",
  card,
  leading,
  renderToken,
}: {
  tokens: string[];
  romaji?: string[] | null;
  states?: TileState[];
  size?: "md" | "lg";
  /** Box each token in a card (Duolingo word-tile look) — used by speak. */
  card?: boolean;
  /** Rendered to the LEFT of the wrapping sentence (e.g. the 🔊 button, Duolingo IMG_2827). */
  leading?: ReactNode;
  renderToken?: (i: number) => ReactNode | null;
}) {
  if (leading) {
    return (
      <div className="flex items-center gap-3">
        {leading}
        <div className="flex flex-1 flex-wrap items-end gap-x-2.5 gap-y-2">
          {tokens.map((tk, i) => {
            const injected = renderToken?.(i);
            if (injected) return <span key={i}>{injected}</span>;
            const st = states?.[i] ?? "neutral";
            return card ? (
              <span key={i} className={cn("rounded-2xl border-2 border-b-4 px-3 py-2 transition-colors", st === "matched" ? "border-success bg-success/10" : st === "active" ? "border-primary bg-primary/10" : st === "wrong" ? "border-error bg-error/10" : "border-border bg-surface")}>
                <TokenTile ja={tk} romaji={romaji?.[i]} state={st} size={size} />
              </span>
            ) : (
              <TokenTile key={i} ja={tk} romaji={romaji?.[i]} state={st} size={size} />
            );
          })}
        </div>
      </div>
    );
  }
  return (
    <div className="flex flex-wrap items-end justify-center gap-x-2.5 gap-y-2">
      {tokens.map((tk, i) => {
        const injected = renderToken?.(i);
        if (injected) return <span key={i}>{injected}</span>;
        const st = states?.[i] ?? "neutral";
        if (card) {
          return (
            <span
              key={i}
              className={cn(
                "rounded-2xl border-2 border-b-4 px-3 py-2 transition-colors",
                st === "matched" ? "border-success bg-success/10" : st === "active" ? "border-primary bg-primary/10" : st === "wrong" ? "border-error bg-error/10" : "border-border bg-surface",
              )}
            >
              <TokenTile ja={tk} romaji={romaji?.[i]} state={st} size={size} />
            </span>
          );
        }
        return <TokenTile key={i} ja={tk} romaji={romaji?.[i]} state={st} size={size} />;
      })}
    </div>
  );
}

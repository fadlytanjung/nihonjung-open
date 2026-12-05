import type { ReactNode } from "react";

import { cn } from "@/shared/lib/cn";

/** Highlight 「…」 reading segments as inline chips so kana/romaji pop out of the prose. */
function highlightBrackets(text: string): ReactNode[] {
  return text.split(/(「[^」]*」)/g).map((part, i) => {
    if (part.startsWith("「") && part.endsWith("」")) {
      return (
        <span
          key={i}
          className="mx-0.5 inline-block rounded-md bg-primary/10 px-1.5 py-0.5 font-jp text-[0.95em] font-semibold text-primary"
        >
          {part.slice(1, -1)}
        </span>
      );
    }
    return <span key={i}>{part}</span>;
  });
}

/**
 * Renders an LLM explanation paragraph as a readable, scannable list: one bullet per
 * sentence with the 「reading (romaji)」 segments highlighted — instead of one dense block.
 */
export function RichJaText({ text, className }: { text: string; className?: string }) {
  const sentences = text
    .split(/(?<=。)/)
    .map((s) => s.trim())
    .filter(Boolean);

  if (sentences.length <= 1) {
    return <p className={cn("leading-relaxed", className)}>{highlightBrackets(text)}</p>;
  }

  return (
    <ul className={cn("space-y-2", className)}>
      {sentences.map((s, i) => (
        <li key={i} className="flex gap-2 leading-relaxed">
          <span className="mt-[0.55rem] size-1.5 shrink-0 rounded-full bg-primary/50" aria-hidden />
          <span>{highlightBrackets(s)}</span>
        </li>
      ))}
    </ul>
  );
}

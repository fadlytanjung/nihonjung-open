import type { ReactNode } from "react";

/** Split note prose into Duolingo-style paragraphs (blank line or single newline after sentence). */
export function splitExplainParagraphs(text: string): string[] {
  const blocks = text.split(/\n\s*\n/).map((p) => p.trim()).filter(Boolean);
  if (blocks.length > 1) return blocks;
  // Single block: break after sentence-ending punctuation before a capital/「
  return text
    .split(/(?<=[.!?。])\s+(?=[A-Z「])/)
    .map((p) => p.trim())
    .filter(Boolean);
}

/** Highlight 「…」 spans and the active token in primary blue (IMG_2805). */
export function renderExplainProse(text: string, focusToken?: string): ReactNode[] {
  const parts: ReactNode[] = [];
  const re = /「[^」]+」/g;
  let last = 0;
  let m: RegExpExecArray | null;
  let key = 0;

  const pushPlain = (chunk: string) => {
    if (!chunk) return;
    if (focusToken && chunk.includes(focusToken)) {
      const bits = chunk.split(focusToken);
      bits.forEach((bit, i) => {
        if (bit) parts.push(<span key={key++}>{bit}</span>);
        if (i < bits.length - 1) {
          parts.push(
            <span key={key++} lang="ja" className="font-bold text-primary">
              {focusToken}
            </span>,
          );
        }
      });
      return;
    }
    parts.push(<span key={key++}>{chunk}</span>);
  };

  while ((m = re.exec(text)) !== null) {
    pushPlain(text.slice(last, m.index));
    parts.push(
      <span key={key++} lang="ja" className="font-bold text-primary">
        {m[0]}
      </span>,
    );
    last = m.index + m[0].length;
  }
  pushPlain(text.slice(last));
  return parts;
}

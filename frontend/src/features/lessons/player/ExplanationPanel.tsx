import { useEffect, useMemo, useState } from "react";
import { motion } from "motion/react";

import type { AnswerResult, ExplainVocabRef } from "@/entities/lessons/types";
import { t, useLang } from "@/shared/i18n";
import { cn } from "@/shared/lib/cn";

import { renderExplainProse, splitExplainParagraphs } from "./explainText";

interface ExplanationPanelProps {
  result: AnswerResult;
}

function RelatedVocabList({ items, lang }: { items: ExplainVocabRef[]; lang: string }) {
  if (!items.length) return null;
  return (
    <ul className="mt-4 space-y-2 border-t border-border pt-3">
      {items.map((v) => {
        // romaji and/or meaning — render only what's present (a null meaning must not show "( )").
        const meaning = (lang === "id" ? v.meaning_id : v.meaning_en) ?? v.meaning_id ?? null;
        const gloss = [v.romaji, meaning].filter(Boolean).join(" · ");
        return (
          <li key={v.ja} className="flex items-baseline gap-2 text-sm leading-snug">
            <span className="text-text-muted">・</span>
            <span lang="ja" className="border-b border-dashed border-primary/50 font-bold text-primary">
              {v.ja}
            </span>
            {gloss ? <span className="text-text-muted">({gloss})</span> : null}
          </li>
        );
      })}
    </ul>
  );
}

/** Duolingo IMG_2805-style explain: tappable sentence tokens + rich teaching card. */
export function ExplanationPanel({ result }: ExplanationPanelProps) {
  const lang = useLang();
  const meta = result.explain_meta;
  const tokens = meta?.tokens?.length ? meta.tokens : [];
  const romaji = meta?.token_romaji ?? [];
  const notesByIndex = useMemo(
    () => Object.fromEntries((meta?.token_notes ?? []).map((n) => [n.index, n])),
    [meta?.token_notes],
  );
  const [focus, setFocus] = useState(meta?.focus_index ?? 0);

  useEffect(() => {
    setFocus(meta?.focus_index ?? 0);
  }, [meta?.focus_index, result.explanation_id]);

  const body = (lang === "id" ? result.explanation_id : result.explanation_en) ?? result.explanation_id;
  const focusNote = notesByIndex[focus];
  const focusToken = tokens[focus];
  const focusNoteText = focusNote
    ? (lang === "id" ? focusNote.note_id : focusNote.note_en) ?? focusNote.note_id
    : null;
  const related =
    focusNote?.related_vocab?.length
      ? focusNote.related_vocab
      : (meta?.related_vocab ?? []);

  const paragraphs = focusNoteText ? splitExplainParagraphs(focusNoteText) : body ? [body] : [];

  return (
    <div className="flex min-h-[24vh] flex-col gap-4 pb-[calc(env(safe-area-inset-bottom)+5rem)]">
      {!paragraphs.length && !result.explanation_romaji ? (
        <p className="text-sm text-text-muted">{t(lang, "lessons.explain.empty")}</p>
      ) : null}

      {tokens.length > 0 && (
        <div className="flex flex-wrap justify-center gap-2 px-1">
          {tokens.map((tok, i) => {
            const isFocus = i === focus;
            const hasNote = !!notesByIndex[i];
            const display = tok === "___" ? "…" : tok;
            // Every token is tappable — ones the LLM wrote a dedicated note for show it; the rest
            // fall back to the general explanation (with the token highlighted) instead of a dead
            // tile. A faint dot marks tokens that carry their own note.
            return (
              <button
                key={`${tok}-${i}`}
                type="button"
                onClick={() => setFocus(i)}
                className={cn(
                  "relative flex min-w-[3.25rem] flex-col items-center rounded-2xl border-2 px-2.5 py-2 transition-colors",
                  isFocus
                    ? "border-primary bg-primary/10 text-text shadow-[var(--shadow-card)]"
                    : "border-border bg-surface text-text",
                )}
              >
                {hasNote && !isFocus ? (
                  <span className="absolute right-1.5 top-1.5 size-1.5 rounded-full bg-primary/60" aria-hidden />
                ) : null}
                {romaji[i] ? (
                  <span className="text-[0.65rem] leading-tight text-text-muted">{romaji[i]}</span>
                ) : null}
                <span lang="ja" className="text-xl font-bold leading-tight">{display}</span>
              </button>
            );
          })}
        </div>
      )}

      <motion.div
        key={`${focus}-${focusNoteText?.slice(0, 24) ?? body?.slice(0, 24)}`}
        initial={{ opacity: 0, y: 8 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.2 }}
        className="rounded-2xl border border-border bg-surface p-4 text-left shadow-[var(--shadow-card)]"
      >
        {paragraphs.map((para, i) => (
          <p
            key={i}
            className={cn(
              "text-[0.95rem] leading-relaxed text-text",
              i > 0 && "mt-3",
            )}
          >
            {renderExplainProse(para, focusToken)}
          </p>
        ))}

        <RelatedVocabList items={related} lang={lang} />

        {/* Legacy items: no token_notes — show romaji under summary */}
        {!focusNoteText && result.explanation_romaji && !tokens.length ? (
          <p className="mt-3 text-sm text-text-muted">{result.explanation_romaji}</p>
        ) : null}
      </motion.div>
    </div>
  );
}

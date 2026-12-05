import { useMemo, useRef, useState } from "react";
import * as wanakana from "wanakana";

import { useImeCandidates } from "@/entities/ime/useImeCandidates";
import { t, useLang } from "@/shared/i18n";
import { applyCandidate, withoutChar, type ImeCandidate } from "@/shared/lib/ime";
import { CandidateBar } from "@/shared/ui/CandidateBar";

interface KanaInputProps {
  value: string;
  onChange: (v: string) => void;
  onSubmit: () => void;
  disabled?: boolean;
  /** The kanji on the card: words containing it are never offered (they would confirm the answer). */
  cardChar?: string;
  /** Called with each candidate the learner picks, so the caller can submit its reading. */
  onPick?: (candidate: ImeCandidate) => void;
}

/**
 * Reading input for kanji recall: romaji becomes hiragana as it is typed, and a candidate bar
 * above the field offers the katakana spelling and the library words that reading belongs to
 * (なに → 何, ナニ) — the same bar as the lesson fields (spec 003). Two things differ here,
 * because the answer is a *reading*: the card's own kanji is never offered, and the caller
 * turns a picked word back into its kana before checking (`toReading`).
 */
export function KanaInput({ value, onChange, onSubmit, disabled, cardChar, onPick }: KanaInputProps) {
  const composing = useRef(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const [osComposing, setOsComposing] = useState(false);
  const lang = useLang();
  const found = useImeCandidates(value, !disabled && !osComposing);
  const candidates = useMemo(() => withoutChar(found, cardChar), [found, cardChar]);

  const handleChange = (raw: string) => {
    if (composing.current) {
      onChange(raw);
      return;
    }
    onChange(wanakana.toHiragana(raw, { IMEMode: true }));
  };

  const pick = (c: ImeCandidate) => {
    onPick?.(c);
    onChange(applyCandidate(value, c));
    inputRef.current?.focus();
  };

  return (
    <div className="w-full">
      <CandidateBar
        candidates={candidates}
        onPick={pick}
        disabled={disabled}
        label={t(lang, "lessons.candidates")}
        className="mb-1 justify-center"
      />
      <input
        ref={inputRef}
        lang="ja"
        inputMode="text"
        autoComplete="off"
        autoCorrect="off"
        autoCapitalize="off"
        spellCheck={false}
        disabled={disabled}
        value={value}
        placeholder={t(lang, "recall.placeholder")}
        aria-label={t(lang, "recall.prompt")}
        className="jp w-full rounded-[var(--radius-xl)] border border-border bg-surface-2 px-4 py-3 text-center text-xl text-text focus-visible:outline-2 focus-visible:outline-brand"
        onChange={(e) => handleChange(e.target.value)}
        onCompositionStart={() => {
          composing.current = true;
          setOsComposing(true);
        }}
        onCompositionEnd={(e) => {
          composing.current = false;
          setOsComposing(false);
          onChange(wanakana.toHiragana(e.currentTarget.value, { IMEMode: true }));
        }}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            onSubmit();
          }
        }}
      />
    </div>
  );
}

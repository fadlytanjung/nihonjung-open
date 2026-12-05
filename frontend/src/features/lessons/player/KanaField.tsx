import { useRef, useState } from "react";
import * as wanakana from "wanakana";

import { useImeCandidates } from "@/entities/ime/useImeCandidates";
import { t, useLang } from "@/shared/i18n";
import { applyCandidate, type ImeCandidate } from "@/shared/lib/ime";
import { CandidateBar } from "@/shared/ui/CandidateBar";

/**
 * Romaji→kana text input (IME-style): typing "hon" yields ほん, "gakusei" → がくせい, so a learner
 * without a Japanese keyboard can answer fill_blank/transform/translate/speak items. Same wanakana
 * IME approach as the kanji recall input (`features/kanji/components/KanaInput`).
 *
 * Above the field, a candidate bar offers the katakana spelling and the library's kanji words
 * for the kana just typed (がくせい → 学生, こーひー → コーヒー); a tap swaps them in (spec 003).
 * The kanji recall input deliberately has no bar — there it would reveal the answer.
 */
const FULL =
  "w-full rounded-2xl border-2 border-border bg-surface-2 px-5 py-4 text-xl text-text outline-none transition-colors placeholder:text-text-muted focus:border-primary focus:bg-surface disabled:opacity-60";

export function KanaField({
  value,
  onChange,
  onSubmit,
  disabled,
  placeholder,
  className,
  autoFocus,
  candidates = true,
}: {
  value: string;
  onChange: (v: string) => void;
  onSubmit?: () => void;
  disabled?: boolean;
  placeholder?: string;
  className?: string;
  autoFocus?: boolean;
  /** Show the katakana/kanji candidate bar above the field. */
  candidates?: boolean;
}) {
  const lang = useLang();
  const inputRef = useRef<HTMLInputElement>(null);
  const composing = useRef(false);
  // While the OS's own Japanese IME is composing it shows its own candidates — stay out of the way.
  const [osComposing, setOsComposing] = useState(false);
  const options = useImeCandidates(value, candidates && !disabled && !osComposing);

  const pick = (c: ImeCandidate) => {
    onChange(applyCandidate(value, c));
    inputRef.current?.focus();
  };

  return (
    <div className="w-full">
      {candidates && (
        <CandidateBar
          candidates={options}
          onPick={pick}
          disabled={disabled}
          label={t(lang, "lessons.candidates")}
          className="mb-1"
        />
      )}
      <input
        ref={inputRef}
        lang="ja"
        inputMode="text"
        autoComplete="off"
        autoCorrect="off"
        autoCapitalize="off"
        spellCheck={false}
        autoFocus={autoFocus}
        disabled={disabled}
        value={value}
        placeholder={placeholder}
        onChange={(e) => {
          const raw = e.target.value;
          onChange(composing.current ? raw : wanakana.toHiragana(raw, { IMEMode: true }));
        }}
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
          if (e.key === "Enter" && onSubmit) {
            e.preventDefault();
            onSubmit();
          }
        }}
        className={className ?? FULL}
      />
    </div>
  );
}

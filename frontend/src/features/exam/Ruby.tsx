import { Fragment } from "react";

import type { JaText } from "@/entities/exam/types";
import { useLang } from "@/shared/i18n";
import { cn } from "@/shared/lib/cn";

import { explanationIn, jaLines, rubyRuns } from "./model/view";

/** Review text with furigana (spec 005, AC-005-15): `{漢字|かんじ}` → `<ruby>`, `[[…]]` underlined,
 * line breaks kept. Plain text without markup renders as is. */
export function RubyText({ markup, className }: { markup: string; className?: string }) {
  return (
    <span className={cn("whitespace-pre-line", className)}>
      {rubyRuns(markup).map((r, k) => {
        const body = r.reading ? (
          <ruby>
            {r.text}
            <rt>{r.reading}</rt>
          </ruby>
        ) : (
          r.text
        );
        return r.underline ? (
          <span key={k} className="underline decoration-2 underline-offset-4">{body}</span>
        ) : (
          <Fragment key={k}>{body}</Fragment>
        );
      })}
    </span>
  );
}

/** A Japanese text for review: furigana over its kanji, the romaji line and the translation in the
 * app language under it (AC-005-15, 17), line by line for a passage. Without a reading (an old
 * copy, a look-alike choice) the text is shown as is. */
export function JaLine({
  text, reading, className, romaji = true,
}: {
  text: string;
  reading?: JaText | null;
  className?: string;
  romaji?: boolean;
}) {
  const lang = useLang();
  if (!reading) {
    return (
      <span className={cn("block", className)}>
        <span lang="ja" className="block leading-[2.1]"><RubyText markup={text} /></span>
      </span>
    );
  }
  const { lang: shown, lines } = jaLines(reading, lang);
  return (
    <span className={cn("block", lines.length > 1 && "space-y-2", className)}>
      {lines.map((l, k) =>
        !l.ruby.trim() ? (
          <span key={k} className="block h-3" aria-hidden />
        ) : (
          <span key={k} className="block">
            <span lang="ja" className="block leading-[2.1]"><RubyText markup={l.ruby} /></span>
            {romaji && l.romaji && (
              <span className="block whitespace-pre-line text-xs text-text-muted" lang="ja-Latn">{l.romaji}</span>
            )}
            {romaji && l.meaning && (
              <span className="block text-sm leading-[1.9] text-text" lang={shown}><RubyText markup={l.meaning} /></span>
            )}
          </span>
        ),
      )}
    </span>
  );
}

/** The explanation in the app language (AC-005-14), with readings over any kanji in it. */
export function Explanation({ fb, className }: { fb: { explanation: string; explanation_en: string | null }; className?: string }) {
  const lang = useLang();
  const { text, lang: shown } = explanationIn(lang, fb);
  return (
    <p className={cn("whitespace-pre-line text-sm leading-[2.1]", className)} lang={shown}>
      <RubyText markup={text} />
    </p>
  );
}

import { CheckCircle2, XCircle } from "lucide-react";

import type { ExamAudio, ExamBuild, ItemReading, JaText } from "@/entities/exam/types";
import { t, useLang } from "@/shared/i18n";
import { cn } from "@/shared/lib/cn";

import { Marked } from "./ExamItemCard";
import { OPTION_NUMBERS, transcriptReading } from "./model/view";
import { Explanation, JaLine } from "./Ruby";

const SPEAKER = { N: "🎙", F: "👩", M: "👨" } as const;

export interface ReviewData {
  heading: string;
  prompt: string | null;
  build: ExamBuild | null;
  passage: string | null;
  audio: ExamAudio | null;
  options: string[];
  answer: number;
  choice: number | null;
  /** Undefined on the review list, where every item is a miss. */
  correct?: boolean;
  explanation: string;
  explanation_en: string | null;
  reading: ItemReading | null;
}

/** The complete correct sentence of an item with a blank or ★ pieces (AC-005-15). */
export function SentenceBlock({ sentence }: { sentence: JaText }) {
  const lang = useLang();
  return (
    <div className="rounded-[var(--radius-md)] border border-success/40 bg-success/5 p-2">
      <p className="text-xs font-semibold text-text-muted">{t(lang, "exam.review.sentence")}</p>
      <JaLine text={sentence.ruby} reading={sentence} />
    </div>
  );
}

/** A transcript with furigana and romaji per line (choukai review). */
export function Transcript({ audio, reading }: { audio: ExamAudio; reading: ItemReading | null }) {
  const lang = useLang();
  return (
    <div className="space-y-1 rounded-[var(--radius-md)] bg-surface-2 p-2 text-sm">
      <p className="text-xs font-semibold text-text-muted">{t(lang, "exam.runner.transcript")}</p>
      <ul className="space-y-1.5">
        {audio.transcript.map((l, k) => (
          <li key={k} className="flex gap-2">
            <span aria-hidden>{SPEAKER[l.speaker]}</span>
            <JaLine text={l.text} reading={transcriptReading(reading, l.text, k)} className="min-w-0 flex-1" />
          </li>
        ))}
      </ul>
    </div>
  );
}

/** One answered item for review (spec 005, AC-005-7/9/14/15): transcript, passage, question and
 * every choice with furigana and romaji, the complete sentence, and the explanation. */
export function ItemReview({ d }: { d: ReviewData }) {
  const lang = useLang();
  const r = d.reading;
  return (
    <div className="space-y-3">
      <p className="flex items-center gap-2 text-xs text-text-muted">
        {d.correct === true && <CheckCircle2 className="size-4 text-success" aria-label={t(lang, "exam.runner.correct")} />}
        {d.correct === false && <XCircle className="size-4 text-error" aria-label={t(lang, "exam.runner.wrong")} />}
        <span lang="ja">{d.heading}</span>
      </p>

      {d.audio && <Transcript audio={d.audio} reading={r} />}

      {d.passage && (
        <details className="rounded-[var(--radius-md)] border border-border p-2 text-sm">
          <summary className="cursor-pointer font-semibold">{t(lang, "exam.review.passage")}</summary>
          <JaLine text={d.passage} reading={r?.passage} className="mt-2" />
        </details>
      )}

      {d.build ? (
        <p lang="ja" className="leading-[2.1]">
          <Marked text={d.build.pre} /> ＿ ＿ ★ ＿ <Marked text={d.build.post} />
        </p>
      ) : (
        d.prompt && <JaLine text={d.prompt} reading={r?.prompt} className="text-base" />
      )}

      <ol className="grid gap-1.5 text-sm">
        {d.options.map((o, k) => {
          const isKey = k === d.answer;
          const isChoice = k === d.choice && !isKey;
          return (
            <li
              key={k}
              className={cn(
                "flex items-start gap-2 rounded-[var(--radius-md)] border-2 px-2 py-1.5",
                isKey ? "border-success bg-success/10" : isChoice ? "border-error bg-error/10" : "border-border",
              )}
            >
              <span
                className={cn(
                  "mt-1 grid size-6 shrink-0 place-items-center rounded-full text-xs font-bold",
                  isKey ? "bg-success text-cream" : isChoice ? "bg-error text-cream" : "border border-border",
                )}
                aria-hidden
              >
                {OPTION_NUMBERS[k]}
              </span>
              <JaLine text={o} reading={r?.options?.[k]} className="min-w-0 flex-1" />
              {(isKey || isChoice) && (
                <span className={cn("mt-1 shrink-0 text-xs font-semibold", isKey ? "text-success" : "text-error")}>
                  {isKey ? t(lang, "exam.review.key") : t(lang, "exam.review.yourChoice")}
                </span>
              )}
            </li>
          );
        })}
      </ol>
      {d.choice === null && (
        <p className="text-xs text-text-muted">{t(lang, "exam.result.yourAnswer", { a: t(lang, "exam.result.blank") })}</p>
      )}

      {r?.sentence && <SentenceBlock sentence={r.sentence} />}

      <Explanation fb={d} />
    </div>
  );
}

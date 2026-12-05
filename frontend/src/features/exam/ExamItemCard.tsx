import { Play, RotateCcw, Volume2 } from "lucide-react";
import type { ReactNode } from "react";

import type { ExamItemView, ExamMode } from "@/entities/exam/types";
import { t, useLang } from "@/shared/i18n";
import { cn } from "@/shared/lib/cn";

import { OPTION_NUMBERS, underlineRuns } from "./model/view";
import { JaLine, RubyText } from "./Ruby";
import { useChoukaiAudio } from "./useChoukaiAudio";

/** Text with `[[…]]` shown underlined, line breaks kept. */
export function Marked({ text, className }: { text: string; className?: string }) {
  return (
    <span className={cn("whitespace-pre-line", className)}>
      {underlineRuns(text).map((r, k) =>
        r.underline ? (
          <span key={k} className="underline decoration-2 underline-offset-4">{r.text}</span>
        ) : (
          <span key={k}>{r.text}</span>
        ),
      )}
    </span>
  );
}

/** One exam item: passage, table, prompt or ★ build, audio, and the answer choices. */
export function ExamItemCard({
  sessionId, mode, item, disabled, onChoose, revealed, below,
}: {
  sessionId: string;
  mode: ExamMode;
  item: ExamItemView;
  disabled: boolean;
  onChoose: (choice: number) => void;
  /** Options to show once known (practice feedback reveals audio-only options). */
  revealed?: string[] | null;
  below?: ReactNode;
}) {
  const lang = useLang();
  const options = item.options ?? revealed ?? null;
  const key = item.feedback?.answer;
  const reading = item.feedback?.reading ?? null; // only once answered (AC-005-15)
  return (
    <article className="space-y-4" lang="ja">
      <p className="text-sm font-semibold text-text-muted">
        {item.mondai_title} · {item.kind}
      </p>
      <p className="text-sm">{item.instruction}</p>

      {item.audio && <AudioPanel sessionId={sessionId} mode={mode} item={item} />}

      {item.passage && (
        <div className="rounded-[var(--radius-md)] border border-border bg-surface-2 p-3 text-base leading-relaxed">
          {reading?.passage ? <RubyText markup={reading.passage.ruby} className="leading-[2.1]" /> : <Marked text={item.passage} />}
        </div>
      )}
      {item.table && (
        <div className="overflow-x-auto rounded-[var(--radius-md)] border border-border">
          <table className="w-full text-sm">
            <thead className="bg-surface-2">
              <tr>{item.table.headers.map((h) => <th key={h} className="px-2 py-1 text-left">{h}</th>)}</tr>
            </thead>
            <tbody>
              {item.table.rows.map((row, r) => (
                <tr key={r} className="border-t border-border">
                  {row.map((cell, c) => <td key={c} className="px-2 py-1">{cell}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {item.build ? (
        <p className="text-lg leading-loose">
          <Marked text={item.build.pre} />{" "}
          {[0, 1, 2, 3].map((k) => (
            <span key={k} className="mx-1 inline-block min-w-12 border-b-2 border-text text-center">
              {k === item.build?.star ? "★" : " "}
            </span>
          ))}{" "}
          <Marked text={item.build.post} />
        </p>
      ) : (
        item.prompt && (reading?.prompt
          ? <JaLine text={item.prompt} reading={reading.prompt} className="text-lg" />
          : <p className="text-lg leading-relaxed"><Marked text={item.prompt} /></p>)
      )}

      {!options && <p className="text-sm text-text-muted" lang={lang}>{t(lang, "exam.runner.audioOptions")}</p>}
      <ol className="grid gap-2" aria-label={item.kind}>
        {Array.from({ length: item.option_count }, (_, k) => {
          const chosen = item.choice === k;
          const look = key === undefined ? (chosen ? "chosen" : "idle") : key === k ? "key" : chosen ? "wrong" : "idle";
          return (
            <li key={k}>
              <button
                type="button"
                disabled={disabled}
                aria-pressed={chosen}
                onClick={() => onChoose(k)}
                className={cn(
                  "flex w-full items-center gap-3 rounded-[var(--radius-md)] border-2 px-3 py-3 text-left text-lg",
                  "transition-colors focus-visible:outline-2 focus-visible:outline-primary disabled:cursor-default",
                  {
                    idle: "border-border bg-surface hover:border-primary/60",
                    chosen: "border-primary bg-primary/10",
                    key: "border-success bg-success/10",
                    wrong: "border-error bg-error/10",
                  }[look],
                )}
              >
                <span
                  className={cn(
                    "grid size-8 shrink-0 place-items-center rounded-full border-2 text-sm font-bold",
                    {
                      idle: "border-border",
                      chosen: "border-primary bg-primary text-cream",
                      key: "border-success bg-success text-cream",
                      wrong: "border-error bg-error text-cream",
                    }[look],
                  )}
                  aria-hidden
                >
                  {OPTION_NUMBERS[k]}
                </span>
                {options ? (
                  reading ? <JaLine text={options[k]} reading={reading.options?.[k]} className="min-w-0" /> : <span>{options[k]}</span>
                ) : (
                  <span className="sr-only">{OPTION_NUMBERS[k]}</span>
                )}
              </button>
            </li>
          );
        })}
      </ol>
      {below}
    </article>
  );
}

function AudioPanel({ sessionId, mode, item }: { sessionId: string; mode: ExamMode; item: ExamItemView }) {
  const lang = useLang();
  const { state, play, canReplay } = useChoukaiAudio(sessionId, item, mode);
  const label =
    state === "loading" ? t(lang, "exam.runner.loadingAudio")
      : state === "playing" ? t(lang, "exam.runner.playing")
        : state === "played" ? (canReplay ? t(lang, "exam.runner.replay") : t(lang, "exam.runner.played"))
          : t(lang, "exam.runner.play");
  const disabled = state === "loading" || state === "playing" || (state === "played" && !canReplay);
  return (
    <div className="space-y-2" lang={lang}>
      <button
        type="button"
        onClick={() => void play()}
        disabled={disabled || state === "failed"}
        className="flex w-full items-center justify-center gap-2 rounded-[var(--radius-md)] border-2 border-voice
                   bg-voice/10 px-4 py-3 font-bold text-text disabled:opacity-60
                   focus-visible:outline-2 focus-visible:outline-primary"
      >
        {state === "playing" ? <Volume2 className="size-5 motion-safe:animate-pulse" aria-hidden />
          : state === "played" && canReplay ? <RotateCcw className="size-5" aria-hidden />
            : <Play className="size-5" aria-hidden />}
        {label}
      </button>
      {state === "failed" && item.audio && (
        <div className="rounded-[var(--radius-md)] border border-warning/50 bg-warning/10 p-3 text-sm">
          <p className="font-semibold">{t(lang, "exam.runner.audioFailed")}</p>
          <p className="mt-1 text-xs text-text-muted">{t(lang, "exam.runner.transcript")}</p>
          <ul className="mt-1 space-y-1" lang="ja">
            {item.audio.transcript.map((l, k) => (
              <li key={k}><b>{l.speaker === "N" ? "🎙" : l.speaker === "F" ? "👩" : "👨"}</b> {l.text}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

import { type ReactNode, useMemo, useState } from "react";
import { motion, useReducedMotion } from "motion/react";
import { Mic, Square } from "lucide-react";
import * as wanakana from "wanakana";

import { lessonsApi } from "@/entities/lessons/api";
import type { AnswerPayload, Exercise, ExerciseContent } from "@/entities/lessons/types";
import { t, useLang } from "@/shared/i18n";
import { RomajiText } from "@/shared/ui/RomajiText";
import { cn } from "@/shared/lib/cn";

import { AudioButton } from "./AudioButton";
import { BuildTiles } from "./BuildTiles";
import { lessonCorrect, lessonTap, lessonWrong } from "./effects";
import { KanaField } from "./KanaField";
import { TokenRow, type TileState } from "./TokenTiles";
import { useSpeech } from "./useSpeech";

export interface ExpectedShape {
  index?: number | null;
  ja?: string | null;
  romaji?: string | null;
  answer_set?: string[];
  order?: number[] | null;
  pairs?: Record<string, string>;
  expected?: string | null;
}

export interface RendererProps {
  exercise: Exercise;
  disabled: boolean;
  graded: { correct: boolean; expected: ExpectedShape } | null;
  onChange: (a: AnswerPayload | null) => void;
  /** Submit immediately without a CHECK tap (match_pairs completes, speak transcript finalizes). */
  onAutoSubmit: (a: AnswerPayload) => void;
  /** Admin preview — interactive tiles/options but no mic or auto-submit. */
  preview?: boolean;
}

/** Strip the trailing punctuation STT engines append (auto-punctuation 。) before display/grade. */
export function cleanTranscript(s: string): string {
  return (s || "").replace(/[\s　。、．，！？!?.,]+$/u, "").trim();
}

const PROMPT_JA = "text-center text-3xl font-bold leading-relaxed text-text";
const cardTile =
  "select-none rounded-2xl border-2 border-border border-b-4 bg-surface px-4 py-3 text-xl text-text " +
  "transition-transform active:translate-y-0.5 active:border-b-2 disabled:opacity-40";

export function ExerciseView(props: RendererProps) {
  switch (props.exercise.type) {
    case "mcq":
      return <McqView {...props} />;
    case "fill_blank":
      return <FillBlankView {...props} />;
    case "transform":
      return <TransformView {...props} />;
    case "translate_word":
      return <TranslateView {...props} />;
    case "build_sentence":
      return <TilesView {...props} listen={false} />;
    case "listen_choose":
      return <TilesView {...props} listen />;
    case "match_pairs":
      return <MatchPairsView {...props} />;
    case "speak_repeat":
      return <SpeakView {...props} />;
    default:
      return null;
  }
}

/** A token-sized blank slot — dashed when empty (no "?" placeholder). */
function BlankSlot({ state, children }: { state: TileState; children: ReactNode }) {
  const empty = children === "" || children == null;
  return (
    <span className="flex flex-col items-center leading-tight">
      <span className="mb-0.5 h-4 text-xs opacity-0">·</span>
      <span
        lang="ja"
        className={cn(
          "min-w-[3.5rem] rounded-xl border-2 border-b-4 px-2 py-1.5 text-center text-3xl font-bold transition-colors",
          empty && "min-w-[4rem] border-dashed",
          state === "matched" ? "border-success text-success" : state === "wrong" ? "border-error text-error" : state === "active" ? "border-primary text-text" : "border-dashed border-border text-text-muted",
        )}
      >
        {empty ? <span className="inline-block h-8 w-full" aria-hidden /> : children}
      </span>
    </span>
  );
}

/** Tokenized sentence + tap options (mcq and fill_blank share this UX). */
function SentenceBlankView({ exercise, disabled, graded, onChange }: RendererProps) {
  const [sel, setSel] = useState<number | null>(null);
  const c = exercise.content;
  const options = c.options ?? [];
  const correctIdx = graded?.expected.index ?? null;
  const tokenized = Array.isArray(c.tokens) && typeof c.blank_index === "number";

  const optionList = (
    <div className="grid grid-cols-1 gap-3">
      {options.map((o, i) => {
        const isSel = sel === i;
        const showCorrect = graded && i === correctIdx;
        const showWrong = graded && isSel && i !== correctIdx;
        return (
          <button
            key={`${o.id}-${i}`}
            type="button"
            disabled={disabled}
            onClick={() => { lessonTap(); setSel(i); onChange({ index: i }); }}
            className={cn(
              cardTile, "flex items-center justify-between text-left",
              isSel && !graded && "border-primary bg-primary/5",
              showCorrect && "animate-[pop-in_0.35s_ease-out] border-success bg-success/10 text-success",
              showWrong && "animate-[shake_0.4s] border-error bg-error/10 text-error",
            )}
          >
            <span lang="ja">{o.id}</span>
            {o.en ? <span className="text-sm text-text-muted">{o.en}</span> : null}
          </button>
        );
      })}
    </div>
  );

  if (tokenized) {
    const blankState: TileState = graded ? (graded.correct ? "matched" : "wrong") : sel != null ? "active" : "neutral";
    const blankFill = graded && !graded.correct
      ? (graded.expected.index != null ? options[graded.expected.index]?.id : options[correctIdx ?? 0]?.id ?? "")
      : sel != null ? options[sel]?.id ?? "" : "";
    return (
      <div className="space-y-10">
        <TokenRow
          tokens={c.tokens!}
          romaji={c.token_romaji}
          renderToken={(i) => (i === c.blank_index ? <BlankSlot state={blankState}>{blankFill}</BlankSlot> : null)}
        />
        {optionList}
      </div>
    );
  }
  return (
    <div className="space-y-6">
      <p lang="ja" className={PROMPT_JA}>{c.sentence_id ?? c.stem ?? c.ja ?? ""}</p>
      {optionList}
    </div>
  );
}

function McqView(props: RendererProps) {
  return <SentenceBlankView {...props} />;
}

/** fill_blank — tap options (preferred). Token-map items without options use typing + TokenRow. */
function FillBlankView(props: RendererProps) {
  const { exercise, disabled, graded, onChange } = props;
  const lang = useLang();
  const [text, setText] = useState("");
  const c = exercise.content;
  const hasTapOptions = (c.options?.length ?? 0) >= 2;
  const tokenized = Array.isArray(c.tokens) && typeof c.blank_index === "number";

  if (hasTapOptions || (tokenized && (c.options?.length ?? 0) > 0)) {
    return <SentenceBlankView {...props} />;
  }

  const set = (v: string) => { setText(v); onChange(v.trim() ? { text: v } : null); };
  const blankState: TileState = graded ? (graded.correct ? "matched" : "wrong") : text.trim() ? "active" : "neutral";
  const blankFill = graded && !graded.correct
    ? (graded.expected.answer_set?.[0] ?? "")
    : text;

  return (
    <div className="space-y-8">
      {tokenized ? (
        <TokenRow
          tokens={c.tokens!}
          romaji={c.token_romaji}
          renderToken={(i) => (i === c.blank_index ? <BlankSlot state={blankState}>{blankFill}</BlankSlot> : null)}
        />
      ) : (
        <p lang="ja" className={PROMPT_JA}>{c.sentence_id ?? c.ja ?? ""}</p>
      )}
      <KanaField value={text} onChange={set} disabled={disabled} placeholder={t(lang, "lessons.typeHere")} />
    </div>
  );
}

function TransformView({ exercise, disabled, onChange }: RendererProps) {
  const lang = useLang();
  const [text, setText] = useState("");
  const c = exercise.content;
  const tokens = c.tokens ?? (c.base ? [c.base] : []);
  const romaji = c.token_romaji ?? (c.base ? [c.romaji ?? ""] : []);

  return (
    <div className="space-y-8">
      {c.instruction_id ? <p className="text-center text-base text-text-muted">
        {c[`instruction_${lang}` as keyof ExerciseContent] as string}
      </p> : null}
      <div className="flex items-center justify-center gap-3">
        <TokenRow tokens={tokens} romaji={romaji} />
        <span className="text-2xl text-text-muted" aria-hidden>→</span>
      </div>
      <KanaField value={text} onChange={(v) => { setText(v); onChange(v.trim() ? { text: v } : null); }} disabled={disabled} placeholder={t(lang, "lessons.typeHere")} />
    </div>
  );
}

function TranslateView({ exercise, disabled, onChange }: RendererProps) {
  const lang = useLang();
  const [text, setText] = useState("");
  const c = exercise.content;
  const cue = lang === "id" ? c.prompt_id : c.prompt_en || c.prompt_id;
  return (
    <div className="space-y-8 text-center">
      <p className="text-3xl font-bold text-text">{cue}</p>
      <KanaField value={text} onChange={(v) => { setText(v); onChange(v.trim() ? { text: v } : null); }} disabled={disabled} placeholder={t(lang, "lessons.typeHere")} />
    </div>
  );
}

/** build_sentence + listen_choose — drag tiles between the word bank and the answer line (and
 * reorder), or tap to move. listen_choose shows a big 🔊 of the full sentence as the prompt. */
function TilesView({ exercise, disabled, graded, onChange, listen }: RendererProps & { listen: boolean }) {
  const lang = useLang();
  const tokens = exercise.content.tokens ?? [];
  const romaji = exercise.content.token_romaji ?? [];
  const cue = lang === "id" ? exercise.content.prompt_id : exercise.content.prompt_en || exercise.content.prompt_id;

  return (
    <div className="space-y-6">
      {listen ? (
        <div className="flex justify-center pb-2">
          {/* Audio is the prompt — fetch the real sentence from the server (the bank is shuffled and
              the answer key never ships), never tokens.join(""). */}
          <AudioButton fetcher={() => lessonsApi.exerciseAudio(exercise.id)} size="lg" />
        </div>
      ) : cue ? (
        <p className="text-center text-base text-text-muted">{cue}</p>
      ) : null}
      <BuildTiles
        tokens={tokens}
        romaji={romaji}
        listen={listen}
        disabled={disabled}
        graded={graded}
        onChange={(order) => onChange(order ? { order } : null)}
      />
    </div>
  );
}

type Side = "left" | "right";

function MatchPairsView({ exercise, disabled, onChange }: RendererProps) {
  const lang = useLang();
  const reduce = useReducedMotion();
  const pairs = exercise.content.pairs ?? [];
  // Left column shows the gloss in the learner's language (left_en when EN, else left_id).
  const label = (p: { left_id: string; left_en?: string }) => (lang === "en" ? p.left_en || p.left_id : p.left_id);
  const leftIdFor = useMemo(
    () => Object.fromEntries(pairs.map((p) => [label(p), p.left_id])),
    [pairs, lang], // eslint-disable-line react-hooks/exhaustive-deps
  );
  const correctFor = useMemo(() => Object.fromEntries(pairs.map((p) => [label(p), p.ja])), [pairs, lang]); // eslint-disable-line react-hooks/exhaustive-deps
  const romajiFor = useMemo(() => Object.fromEntries(pairs.map((p) => [p.ja, p.romaji])), [pairs]);
  const lefts = useMemo(() => pairs.map(label), [pairs, lang]); // eslint-disable-line react-hooks/exhaustive-deps
  const rights = useMemo(() => shuffle(pairs.map((p) => p.ja)), [pairs]);

  const [active, setActive] = useState<{ side: Side; value: string } | null>(null);
  const [matched, setMatched] = useState<Record<string, string>>({}); // left_id → ja
  const [wrong, setWrong] = useState<{ left?: string; ja?: string } | null>(null);
  // Only the pair that JUST matched animates (clears after the bounce) — others stay static green.
  const [justMatched, setJustMatched] = useState<{ left: string; ja: string } | null>(null);

  const isMatched = (side: Side, v: string) => (side === "left" ? !!matched[v] : Object.values(matched).includes(v));

  const tap = (side: Side, value: string) => {
    if (disabled || isMatched(side, value)) return;
    if (!active || active.side === side) { lessonTap(); setActive({ side, value }); return; }
    // opposite side selected → resolve a pair
    const left = side === "left" ? value : active.value;
    const ja = side === "right" ? value : active.value;
    setActive(null);
    if (correctFor[left] === ja) {
      const next = { ...matched, [left]: ja };
      setMatched(next);
      setJustMatched({ left, ja });
      lessonCorrect();
      window.setTimeout(() => setJustMatched(null), 380);
      if (Object.keys(next).length === lefts.length) {
        onChange({
          pairs: Object.fromEntries(
            Object.entries(next).map(([leftLabel, jaVal]) => [leftIdFor[leftLabel] ?? leftLabel, jaVal]),
          ),
        });
      }
    } else {
      setWrong({ left, ja });
      lessonWrong();
      window.setTimeout(() => setWrong(null), 400);
    }
  };

  const stateOf = (side: Side, v: string): TileState =>
    isMatched(side, v) ? "matched"
      : active?.side === side && active.value === v ? "active"
      : (side === "left" ? wrong?.left === v : wrong?.ja === v) ? "wrong"
      : "neutral";

  const Cell = ({ side, value }: { side: Side; value: string }) => {
    const st = stateOf(side, value);
    const bounce = !reduce && (side === "left" ? justMatched?.left === value : justMatched?.ja === value);
    const shake = !reduce && (side === "left" ? wrong?.left === value : wrong?.ja === value);
    return (
      <motion.button
        type="button"
        disabled={disabled || isMatched(side, value)}
        onClick={() => tap(side, value)}
        animate={bounce ? { scale: [1, 1.12, 1] } : shake ? { x: [0, -6, 6, 0] } : {}}
        transition={{ duration: 0.35 }}
        className={cn(
          "flex h-[4.5rem] w-full flex-col items-center justify-center rounded-2xl border-2 border-b-4 px-3 transition-colors disabled:opacity-100",
          st === "matched" ? "border-success bg-success/15 text-success" : st === "active" ? "border-primary bg-primary/10" : st === "wrong" ? "border-error bg-error/10 text-error" : "border-border bg-surface text-text",
        )}
      >
        {side === "right" ? (
          <>
            {romajiFor[value] ? <span className="text-xs text-text-muted">{romajiFor[value]}</span> : null}
            <span lang="ja" className="text-2xl font-bold">{value}</span>
          </>
        ) : (
          <span className="text-lg">{value}</span>
        )}
      </motion.button>
    );
  };

  return (
    <div className="space-y-4">
      <p className="text-center text-sm text-text-muted">
        {t(lang, "lessons.matchProgress", { done: Object.keys(matched).length, total: lefts.length })}
      </p>
      <div className="grid grid-cols-2 gap-3">
        <div className="grid auto-rows-fr gap-3">
          {lefts.map((l) => <Cell key={l} side="left" value={l} />)}
        </div>
        <div className="grid auto-rows-fr gap-3">
          {rights.map((r) => <Cell key={r} side="right" value={r} />)}
        </div>
      </div>
    </div>
  );
}

/** speak_repeat — real mic (STT, server VAD). The target sentence is shown as tiles with per-token
 * romaji; each tile turns green LIVE as the partial transcript matches it; the final transcript
 * auto-checks. Falls back to typing when no mic. No percentage — just the coloring. */
function SpeakPreview({ exercise }: { exercise: Exercise }) {
  const c = exercise.content;
  const tokens = c.tokens ?? [];
  const romaji = c.token_romaji ?? [];

  return (
    <div className="space-y-8 text-center">
      {tokens.length ? (
        <TokenRow
          card
          leading={c.ja ? <AudioButton text={c.ja} size="lg" /> : undefined}
          tokens={tokens}
          romaji={romaji}
        />
      ) : (
        <div className="flex items-center justify-center gap-3">
          {c.ja ? <AudioButton text={c.ja} size="lg" /> : null}
          <RomajiText ja={c.ja ?? ""} romaji={c.romaji} className="text-3xl font-bold" jaClassName="text-3xl" />
        </div>
      )}
    </div>
  );
}

function SpeakView(props: RendererProps) {
  if (props.preview) return <SpeakPreview exercise={props.exercise} />;
  return <SpeakInteractive {...props} />;
}

function SpeakInteractive({ exercise, disabled, onChange, onAutoSubmit }: RendererProps) {
  const lang = useLang();
  const reduce = useReducedMotion();
  const c = exercise.content;
  const [typed, setTyped] = useState("");
  const [final, setFinal] = useState("");
  const [fallback, setFallback] = useState(false);
  const speech = useSpeech((tr) => {
    const clean = cleanTranscript(tr);
    setFinal(clean);
    if (clean) onAutoSubmit({ spoken_text: clean });
  });

  // final persists after the stream ends so the green coloring stays through grading (IMG_2802).
  const heard = norm(final || cleanTranscript(speech.partial) || typed);
  const tokens = c.tokens ?? [];
  const romaji = c.token_romaji ?? [];
  const matched = tokens.map((tk) => !!norm(tk) && heard.includes(norm(tk)));
  const useText = fallback || !speech.supported;

  return (
    <div className="space-y-8 text-center">
      {/* 🔊 sits to the LEFT of the sentence (Duolingo IMG_2827) — plays the real Frieren voice */}
      {tokens.length ? (
        <TokenRow
          card
          leading={c.ja ? <AudioButton text={c.ja} size="lg" /> : undefined}
          tokens={tokens}
          romaji={romaji}
          states={matched.map((m) => (m ? "matched" : "neutral"))}
        />
      ) : (
        <div className="flex items-center justify-center gap-3">
          {c.ja ? <AudioButton text={c.ja} size="lg" /> : null}
          <RomajiText ja={c.ja ?? ""} romaji={c.romaji} className="text-3xl font-bold" jaClassName="text-3xl" />
        </div>
      )}

      {useText ? (
        <div className="space-y-2">
          <KanaField
            value={typed}
            onChange={(v) => { setTyped(v); onChange(v.trim() ? { spoken_text: cleanTranscript(v) } : null); }}
            onSubmit={() => { const cl = cleanTranscript(typed); if (cl) onAutoSubmit({ spoken_text: cl }); }}
            disabled={disabled}
            placeholder={t(lang, "lessons.typeHere")}
          />
          {speech.supported && (
            <button type="button" className="text-sm text-primary" onClick={() => setFallback(false)}>🎤 {t(lang, "lessons.speakInstead")}</button>
          )}
        </div>
      ) : (
        <div className="flex flex-col items-center gap-3">
          <motion.button
            type="button"
            disabled={disabled || speech.processing}
            onClick={() => (speech.listening ? speech.stop() : speech.start())}
            animate={speech.listening && !reduce ? { scale: [1, 1.08, 1] } : {}}
            transition={{ repeat: Infinity, duration: 1 }}
            className={cn("flex size-20 items-center justify-center rounded-full text-white shadow-[var(--shadow-card)]", speech.listening ? "bg-error" : "bg-primary")}
            aria-label={speech.listening ? "stop" : "speak"}
          >
            {speech.listening ? <Square className="size-8" /> : <Mic className="size-9" />}
          </motion.button>
          <p className="min-h-[1.5rem] text-sm text-text-muted" aria-live="polite">
            {speech.processing ? "…" : speech.listening ? t(lang, "lessons.listening") : ""}
          </p>
          {!disabled && (
            <button type="button" className="text-sm text-text-muted underline" onClick={() => setFallback(true)}>{t(lang, "lessons.typeInstead")}</button>
          )}
        </div>
      )}
    </div>
  );
}

// ── helpers ──────────────────────────────────────────────────────────────
function shuffle<T>(arr: T[]): T[] {
  const a = [...arr];
  for (let i = a.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [a[i], a[j]] = [a[j], a[i]];
  }
  return a;
}

/** Kana-normalize for matching: katakana→hiragana, drop spaces/punctuation (incl. the trailing 。). */
const norm = (s: string) => wanakana.toHiragana((s || "").replace(/[\s　。、,.!?！？]/g, ""), { IMEMode: false });

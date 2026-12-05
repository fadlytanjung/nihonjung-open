/** Pure view logic for exam practice (spec 005). No React, no I/O — tested in view.test.ts. */
import type { ExamResult, ExamSession, HistoryItem, ItemReading, JaText, PredictedSection } from "@/entities/exam/types";

/** Mondai ids from backend/docs/10 §8c with their Japanese type names (content, not UI copy). */
export const SECTIONS = [
  { id: "moji", n: 1, ja: "文字・語彙" },
  { id: "bunpou", n: 2, ja: "文法・読解" },
  { id: "choukai", n: 3, ja: "聴解" },
] as const;

export const MONDAI = [
  { id: "moji_1", section: "moji", ja: "もんだい1 漢字読み" },
  { id: "moji_2", section: "moji", ja: "もんだい2 表記" },
  { id: "moji_3", section: "moji", ja: "もんだい3 文脈規定" },
  { id: "moji_4", section: "moji", ja: "もんだい4 言い換え類義" },
  { id: "bunpou_1", section: "bunpou", ja: "もんだい1 文法形式" },
  { id: "bunpou_2", section: "bunpou", ja: "もんだい2 文の組み立て" },
  { id: "bunpou_3", section: "bunpou", ja: "もんだい3 文章の文法" },
  { id: "dokkai_4", section: "bunpou", ja: "もんだい4 内容理解（短文）" },
  { id: "dokkai_5", section: "bunpou", ja: "もんだい5 内容理解（中文）" },
  { id: "dokkai_6", section: "bunpou", ja: "もんだい6 情報検索" },
  { id: "choukai_1", section: "choukai", ja: "もんだい1 課題理解" },
  { id: "choukai_2", section: "choukai", ja: "もんだい2 ポイント理解" },
  { id: "choukai_3", section: "choukai", ja: "もんだい3 発話表現" },
  { id: "choukai_4", section: "choukai", ja: "もんだい4 即時応答" },
] as const;

export const mondaiLabel = (id: string): string => MONDAI.find((m) => m.id === id)?.ja ?? id;

const pct = (x: number, max: number) => Math.max(0, Math.min(100, (x / max) * 100));

/** Positions (in %) for a range bar: the 80 % range, the estimate and the pass mark. */
export function rangeBar(p: PredictedSection) {
  return {
    left: pct(p.low, p.max),
    width: pct(p.high, p.max) - pct(p.low, p.max),
    estimate: pct(p.estimate, p.max),
    mark: pct(p.pass_mark, p.max),
    safe: p.low >= p.pass_mark,
  };
}

export const likelihoodPercent = (x: number): number => Math.round(Math.max(0, Math.min(1, x)) * 100);

/** The newest unfinished mock exam, to resume instead of starting another. */
export const openSimulation = (history: HistoryItem[]): HistoryItem | undefined =>
  history.find((h) => h.mode === "simulation" && h.status === "open");

/** Splits `[[…]]` markup into plain and underlined runs. */
export function underlineRuns(text: string): { text: string; underline: boolean }[] {
  const out: { text: string; underline: boolean }[] = [];
  const re = /\[\[(.+?)\]\]/g;
  let last = 0;
  for (let m = re.exec(text); m; m = re.exec(text)) {
    if (m.index > last) out.push({ text: text.slice(last, m.index), underline: false });
    out.push({ text: m[1], underline: true });
    last = m.index + m[0].length;
  }
  if (last < text.length) out.push({ text: text.slice(last), underline: false });
  return out;
}

export interface RubyRun {
  text: string;
  reading?: string;
  underline: boolean;
}

/** Splits review markup (AC-005-15): `[[…]]` underlines, `{漢字|かんじ}` puts a reading over a kanji run. */
export function rubyRuns(markup: string): RubyRun[] {
  const out: RubyRun[] = [];
  const re = /\[\[|\]\]|\{([^{}|]+)\|([^{}|]+)\}/g;
  let underline = false;
  let last = 0;
  const push = (text: string, reading?: string) => {
    if (text) out.push(reading ? { text, reading, underline } : { text, underline });
  };
  for (let m = re.exec(markup); m; m = re.exec(markup)) {
    push(markup.slice(last, m.index));
    if (m[0] === "[[") underline = true;
    else if (m[0] === "]]") underline = false;
    else push(m[1], m[2]);
    last = m.index + m[0].length;
  }
  push(markup.slice(last));
  return out;
}

/** The text a reading stands for: readings dropped, `[[…]]` kept. */
export const plainText = (markup: string): string => markup.replace(/\{([^{}|]+)\|[^{}|]+\}/g, "$1");

const SPOKEN_NUMBERS: Record<string, string> = { いち: "ichi", に: "ni", さん: "san", よん: "yon" };
const SPOKEN_DIGITS: Record<string, string> = { いち: "1", に: "2", さん: "3", よん: "4" };

/** The reading of transcript line `k` (AC-005-15): its script line, the question read again, or a
 * spoken choice (いち、…) built from that choice's reading. Null when none is known. */
export function transcriptReading(r: ItemReading | null, text: string, k: number): JaText | null {
  if (!r) return null;
  const own = r.script?.[k];
  if (own && plainText(own.ruby) === text) return own;
  const same = [...(r.script ?? []), r.ask].find((x) => x && plainText(x.ruby) === text);
  if (same) return same;
  const spoken = /^(いち|に|さん|よん)、(.+)$/.exec(text);
  const choice = spoken && r.options?.find((o) => o && plainText(o.ruby) === spoken[2]);
  if (!spoken || !choice) return null;
  const n = SPOKEN_DIGITS[spoken[1]];
  return {
    ruby: `${spoken[1]}、${choice.ruby}`,
    romaji: choice.romaji ? `${SPOKEN_NUMBERS[spoken[1]]}, ${choice.romaji}` : null,
    meaning_id: choice.meaning_id ? `${n}. ${choice.meaning_id}` : null,
    meaning_en: choice.meaning_en ? `${n}. ${choice.meaning_en}` : null,
  };
}

/** The translation of a text in the app language, else the other one (AC-005-17). */
export function meaningIn(lang: "id" | "en", r: JaText): { text: string; lang: "id" | "en" } | null {
  const own = lang === "en" ? r.meaning_en : r.meaning_id;
  if (own) return { text: own, lang };
  const other = lang === "en" ? r.meaning_id : r.meaning_en;
  return other ? { text: other, lang: lang === "en" ? "id" : "en" } : null;
}

export interface JaLineParts {
  ruby: string;
  romaji: string | null;
  meaning: string | null;
}

/** A text for review split into lines of Japanese, romaji and translation (AC-005-15, 17), so a
 * passage reads line by line. Romaji that does not line up keeps the text as one block. */
export function jaLines(r: JaText, lang: "id" | "en"): { lang: "id" | "en"; lines: JaLineParts[] } {
  const m = meaningIn(lang, r);
  const ruby = r.ruby.split("\n");
  const romaji = r.romaji?.split("\n") ?? null;
  const meaning = m?.text.split("\n") ?? null;
  const fits = (xs: string[] | null) => xs === null || xs.length === ruby.length;
  if (ruby.length === 1 || !fits(romaji) || !fits(meaning)) {
    return { lang: m?.lang ?? lang, lines: [{ ruby: r.ruby, romaji: r.romaji, meaning: m?.text ?? null }] };
  }
  return {
    lang: m?.lang ?? lang,
    lines: ruby.map((line, k) => ({ ruby: line, romaji: romaji ? romaji[k] : null, meaning: meaning ? meaning[k] : null })),
  };
}

/** The explanation in the app language (AC-005-14); an old copy without English shows Indonesian. */
export function explanationIn(
  lang: "id" | "en",
  fb: { explanation: string; explanation_en: string | null },
): { text: string; lang: "id" | "en" } {
  return lang === "en" && fb.explanation_en ? { text: fb.explanation_en, lang: "en" } : { text: fb.explanation, lang: "id" };
}

/** Milliseconds left in a section, using the server clock offset taken when the session loaded. */
export function msLeft(deadline: string | null, nowMs: number, offsetMs: number): number | null {
  if (!deadline) return null;
  return Math.max(0, Date.parse(deadline) - (nowMs + offsetMs));
}

export function clock(ms: number): string {
  const total = Math.ceil(ms / 1000);
  const m = Math.floor(total / 60);
  const s = total % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

/** Where the learner is in a session: the open section, or a break before the next pending one. */
export function phase(s: ExamSession):
  | { kind: "result" }
  | { kind: "section"; n: number }
  | { kind: "break"; done: number; next: number; minutes: number } {
  if (s.status === "submitted") return { kind: "result" };
  const open = s.sections.find((x) => x.state === "open");
  if (open) return { kind: "section", n: open.n };
  const next = s.sections.find((x) => x.state === "pending");
  const done = [...s.sections].reverse().find((x) => x.state === "closed");
  if (next) return { kind: "break", done: done?.n ?? 0, next: next.n, minutes: next.minutes ?? 0 };
  return { kind: "result" };
}

/** Items of the current section (practice sessions have one section holding every item). */
export function itemsOf(s: ExamSession, sectionN: number) {
  return s.mode === "practice" ? s.items : s.items.filter((i) => i.section === sectionN);
}

/** Option labels as on the real answer sheet. */
export const OPTION_NUMBERS = ["1", "2", "3", "4"] as const;

/** Simulation rule (AC-005-6): a choukai clip plays once; practice may replay. */
export const audioKey = (sessionId: string, index: number) => `exam:${sessionId}:${index}:played`;
export const canPlay = (mode: "simulation" | "practice", played: boolean) => mode === "practice" || !played;

/** Count of unanswered items in a list. */
export const unanswered = (items: { choice: number | null }[]) => items.filter((i) => i.choice === null).length;

/** The key as the learner should read it: "2. かようび" (audio-only items reveal the text now). */
export function answerText(fb: { answer: number; options: string[] }): string {
  return `${OPTION_NUMBERS[fb.answer]}. ${fb.options[fb.answer] ?? ""}`.trim();
}

/** Right answers out of graded items (practice has no section score unless a whole section was covered). */
export function rightCount(r: ExamResult): { correct: number; total: number } {
  const total = r.by_mondai.reduce((n, m) => n + m.total, 0);
  return { correct: r.by_mondai.reduce((n, m) => n + m.correct, 0), total };
}

export const share = (correct: number, total: number): number => (total ? Math.round((correct / total) * 100) : 0);

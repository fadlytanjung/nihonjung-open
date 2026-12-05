/** Exam practice wire types — mirror backend/docs/10-api-contract.md §8c (spec 005). snake_case. */

export type ExamMode = "simulation" | "practice";
export type SectionState = "pending" | "open" | "closed";

export interface ScriptLine {
  speaker: "N" | "F" | "M";
  text: string;
}

export interface ExamAudio {
  lines: number;
  transcript: ScriptLine[];
}

export interface ExamBuild {
  pre: string;
  post: string;
  /** ★ slot (0–3) among the four blanks. */
  star: number;
}

export interface ExamTable {
  headers: string[];
  rows: string[][];
}

/** Japanese text for review (AC-005-15): `ruby` is the shown text with `{漢字|かんじ}` readings over
 * kanji runs and `[[…]]` underlines kept; `romaji` is the line under it. */
export interface JaText {
  ruby: string;
  romaji: string | null;
  /** The translation, one line per line of `ruby` (AC-005-17); null for particles, fragments,
   * readings and look-alikes. */
  meaning_id: string | null;
  meaning_en: string | null;
}

/** Readings of an answered item (never sent before). `sentence` is the complete correct sentence of
 * an item with a blank or ★ pieces; `options[k]` is null for a 表記 look-alike. */
export interface ItemReading {
  prompt: JaText | null;
  sentence: JaText | null;
  passage: JaText | null;
  ask: JaText | null;
  options: (JaText | null)[] | null;
  script: JaText[] | null;
}

export interface ItemFeedback {
  correct: boolean;
  answer: number;
  /** Indonesian; `explanation_en` is English (null only for an old session copy). Both may carry
   * `{漢字|かんじ}` readings. */
  explanation: string;
  explanation_en: string | null;
  options: string[];
  reading: ItemReading | null;
}

export interface ExamItemView {
  index: number;
  section: number;
  mondai: string;
  mondai_title: string;
  kind: string;
  instruction: string;
  /** `[[…]]` marks the underlined part. */
  prompt: string | null;
  passage: string | null;
  group: string | null;
  table: ExamTable | null;
  build: ExamBuild | null;
  /** null when the options are audio-only (choukai_3, choukai_4). */
  options: string[] | null;
  option_count: number;
  audio: ExamAudio | null;
  choice: number | null;
  feedback: ItemFeedback | null;
}

export interface ExamSection {
  n: number;
  id: string;
  title: string;
  minutes: number | null;
  state: SectionState;
  deadline: string | null;
  closed_at: string | null;
}

export interface Shortfall {
  mondai: string;
  wanted: number;
  served: number;
}

export interface SectionScore {
  score: number;
  max: number;
  pass_mark: number;
  passed: boolean;
}

export interface Scores {
  language: SectionScore | null;
  listening: SectionScore | null;
  total: SectionScore | null;
}

export interface MondaiStat {
  mondai: string;
  title: string;
  correct: number;
  total: number;
}

export interface ItemResult {
  index: number;
  choice: number | null;
  answer: number;
  correct: boolean;
  explanation: string;
  explanation_en: string | null;
  options: string[];
}

export interface ExamResult {
  scores: Scores;
  passed: boolean | null;
  by_mondai: MondaiStat[];
  weakest: string[];
  items: ItemResult[];
}

export interface ExamSession {
  id: string;
  mode: ExamMode;
  scope: string | null;
  status: "open" | "submitted";
  set_version: string;
  created_at: string;
  submitted_at: string | null;
  server_now: string;
  sections: ExamSection[];
  shortfall: Shortfall[];
  items: ExamItemView[];
  result: ExamResult | null;
}

export interface AnswerResponse {
  saved: boolean;
  feedback: ItemFeedback | null;
}

export interface HistoryItem {
  id: string;
  mode: ExamMode;
  scope: string | null;
  status: "open" | "submitted";
  created_at: string;
  submitted_at: string | null;
  scores: Scores | null;
  answered: number;
  total: number;
}

export interface PredictedSection {
  estimate: number;
  low: number;
  high: number;
  max: number;
  pass_mark: number;
}

export interface Prediction {
  min_items: number;
  answered: { language: number; listening: number };
  language: PredictedSection | null;
  listening: PredictedSection | null;
  total: PredictedSection | null;
  pass_likelihood: number | null;
}

export interface ReviewItem {
  item_id: string;
  mondai: string;
  kind: string;
  prompt: string | null;
  build: ExamBuild | null;
  passage: string | null;
  table: ExamTable | null;
  audio: ExamAudio | null;
  options: string[];
  answer: number;
  explanation: string;
  explanation_en: string | null;
  reading: ItemReading | null;
  last_choice: number | null;
  missed_at: string;
}

/**
 * Wire types for the Lessons delivery API (backend/docs/42). Kept `snake_case` to match the
 * backend envelope (same convention as `entities/kanji`). `content` arrives WITHOUT answers — the
 * server strips the answer-revealing keys (mcq/fill_blank `ja`, build_sentence `translation_id`).
 */
export type ExerciseType =
  | "mcq"
  | "fill_blank"
  | "transform"
  | "translate_word"
  | "build_sentence"
  | "listen_choose"
  | "match_pairs"
  | "speak_repeat";

export type ChapterState = "done" | "active" | "locked";

export interface ChapterNode {
  chapter_id: string;
  chapter_no: number;
  title_id: string | null;
  title_en: string | null;
  order_index: number;
  total: number;
  completed: number;
  parts_total: number;
  completed_parts: number;
  state: ChapterState;
  xp: number;
}

export interface LessonPath {
  chapters: ChapterNode[];
}

export interface McqOption {
  id: string;
  en?: string;
}

export interface MatchPair {
  ja: string;
  reading?: string;
  romaji?: string;
  left_id: string;
  left_en?: string;
}

/** The renderable content (answer-free). Fields are per-type; a renderer reads what it needs. */
export interface ExerciseContent {
  sentence_id?: string;
  stem?: string;
  stem_id?: string;
  ja?: string;
  base?: string;
  romaji?: string;
  prompt_id?: string;
  prompt_en?: string;
  instruction_id?: string;
  options?: McqOption[];
  tokens?: string[];
  token_romaji?: string[];
  /** Index in `tokens` that is the blank (fill_blank). The token at this index is masked to "___". */
  blank_index?: number;
  pairs?: MatchPair[];
  audio_asset_id?: string | null;
  image_asset_id?: string | null;
}

export interface Exercise {
  id: string;
  type: ExerciseType;
  skill: string;
  content: ExerciseContent;
  audio_asset_ids: string[];
}

export interface LessonSessionInfo {
  id: string;
  chapter_id: string;
  part_index: number;
  parts_total: number;
  completed: number;
  total: number;
}

export interface LessonSession {
  session: LessonSessionInfo;
  exercises: Exercise[];
}

/** Type-specific submit payloads (backend/docs/42 §4). */
export type AnswerPayload =
  | { index: number }
  | { option_id: string }
  | { text: string }
  | { order: number[] }
  | { pairs: Record<string, string> }
  | { spoken_text: string }
  | null;

export interface AnswerRequest {
  session_id: string;
  answer: AnswerPayload;
  lang: string;
  elapsed_ms?: number | null;
  spoken_text?: string | null;
}

export interface SourceRef {
  source_id: string;
  file_name: string | null;
  page: number | null;
}

export interface ExplainVocabRef {
  ja: string;
  romaji?: string | null;
  meaning_id?: string | null;
  meaning_en?: string | null;
}

export interface ExplainTokenNote {
  index: number;
  note_id?: string | null;
  note_en?: string | null;
  related_vocab?: ExplainVocabRef[];
}

export interface ExplainMeta {
  focus_index?: number | null;
  tokens?: string[];
  token_romaji?: string[];
  token_notes?: ExplainTokenNote[];
  related_vocab?: ExplainVocabRef[];
}

export interface AnswerResult {
  correct: boolean;
  expected: unknown;
  explanation_id: string | null;
  explanation_en: string | null;
  explanation_romaji: string | null;
  explain_meta?: ExplainMeta | null;
  meaning_id: string | null;
  meaning_en: string | null;
  ja: string | null;
  romaji: string | null;
  source: SourceRef | null;
  xp: number;
  combo: number;
  part_done: boolean;
  perfect: boolean | null;
  stars: number | null;
  chapter_done: boolean;
  unlocked_next: boolean;
}

export type FeedbackReason = "wrong_answer" | "bad_audio" | "typo" | "unclear" | "other";

export interface FeedbackRequest {
  vote: "up" | "down";
  reason?: FeedbackReason | null;
  comment?: string | null;
  lang: string;
}

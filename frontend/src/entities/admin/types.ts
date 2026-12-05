// Admin DTOs — kept snake_case to match the API directly (internal admin surface).

export interface ChapterAdmin {
  id: string;
  level: string;
  chapter_no: number;
  title_id: string | null;
  title_en: string | null;
  order_index: number;
  status: string;
  exercise_count: number;
  material_source_count: number;
}

export interface BackfillEvidenceResult {
  scanned: number;
  updated: number;
  skipped: number;
  failed: number;
}

export interface ExerciseAdmin {
  id: string;
  chapter_id: string;
  type: string;
  skill: string;
  difficulty: number;
  position: number;
  content: Record<string, unknown>;
  grading: Record<string, unknown>;
  explanation_id: string | null;
  explanation_en: string | null;
  explanation_romaji: string | null;
  evidence_chunk_ids: string[];
  source_id: string | null;
  page: number | null;
  status: string;
  edited: boolean;
  version: number;
}

export interface GenerationRun {
  id: string;
  chapter_id: string;
  status: string;
  params: Record<string, unknown>;
  model: string | null;
  totals: Record<string, unknown> | null;
  error: string | null;
  created_at: string | null;
  finished_at: string | null;
}

export interface Revision {
  id: string;
  exercise_id: string;
  version: number;
  status: string; // proposed | applied | rejected | history
  change_kind: string;
  snapshot: Record<string, unknown>;
  instruction: string | null;
  note: string | null;
  created_at: string | null;
  resolved_at: string | null;
}

export interface StagedUpload {
  upload_id: string;
  file_name: string;
  page_count: number | null;
  status: string;
}

export interface StagedSlice {
  source_id: string;
  chapter_no: number | null;
  page_start: number | null;
  page_end: number | null;
  status: string;
  chunk_count: number;
}

export interface StagedOriginal {
  upload_id: string;
  file_name: string;
  mime_type: string | null;
  page_count: number | null;
  status: string;
  slices: StagedSlice[];
}

export interface SliceSpec {
  page_from: number;
  page_to: number;
  chapter_no: number;
  title_id?: string | null;
  title_en?: string | null;
}

export interface ProcessResultItem {
  source_id: string;
  chapter_id: string | null;
  chapter_no: number | null;
  status: string; // ingesting | duplicate
}

export interface ProcessOut {
  upload_id: string;
  items: ProcessResultItem[];
}

export interface Page<T> {
  items: T[];
  total: number;
}

export interface AdminUsageRow {
  user_id: string;
  display_name: string | null;
  email: string;
  audio_seconds: number;
  tokens_in: number;
  tokens_out: number;
  est_cost_usd: number;
}

export interface AdminUsageTotals {
  audio_seconds: number;
  tokens_in: number;
  tokens_out: number;
  est_cost_usd: number;
}

export interface AdminUsagePage {
  ceiling_usd: number;
  from: string;
  to: string;
  items: AdminUsageRow[];
  total: number;
  totals: AdminUsageTotals;
}

export interface FeedbackExerciseSummary {
  id: string;
  chapter_id: string;
  chapter_no: number | null;
  chapter_title: string | null;
  type: string;
  position: number;
  content: Record<string, unknown>;
  grading: Record<string, unknown>;
  explanation_id: string | null;
  explanation_en: string | null;
  explanation_romaji: string | null;
  evidence_chunk_ids: string[];
  source_id: string | null;
  page: number | null;
  status: string;
  edited?: boolean;
}

export interface FeedbackReport {
  id: string;
  exercise_id: string;
  user_id: string;
  user_email: string | null;
  vote: string | null;
  reason: string | null;
  comment: string | null;
  lang: string;
  status: string;
  created_at: string | null;
  exercise: FeedbackExerciseSummary;
}

export interface EvidenceChunk {
  id: string;
  page: number | null;
  section_path: string[];
  md: string;
}

export interface ExerciseEvidence {
  exercise_id: string;
  chunks: EvidenceChunk[];
  markdown: string;
}

export interface SourceAdmin {
  id: string;
  file_name: string;
  original_name: string | null;
  mime_type: string | null;
  lesson: number | null;
  jlpt: string | null;
  status: string;
  chunk_count: number;
  page_count: number | null;
  page_start: number | null;
  page_end: number | null;
  has_file: boolean;
  is_image: boolean;
}

export interface SignedUrl {
  url: string;
  mime_type: string | null;
  is_image: boolean;
}

export interface MaterialSource {
  source_id: string;
  file_name: string | null;
  lesson: number | null;
  chunk_count: number;
}

export interface ChapterMaterial {
  chapter_no: number;
  chunk_count: number;
  sources: MaterialSource[];
  markdown_preview: string;
}

// Ordered to emphasize JLPT / Duolingo-style production over passive recognition (mcq last).
export const EXERCISE_TYPES = [
  "fill_blank",
  "build_sentence",
  "match_pairs",
  "translate_word",
  "speak_repeat",
  "listen_choose",
  "mcq",
  "transform",
] as const;

export const TYPE_LABEL: Record<string, string> = {
  fill_blank: "Isi rumpang",
  build_sentence: "Susun kalimat",
  match_pairs: "Cocokkan pasangan",
  translate_word: "Terjemahkan kata",
  speak_repeat: "Dengar & ucap",
  listen_choose: "Dengar & pilih",
  mcq: "Pilihan ganda",
  transform: "Ubah bentuk",
};

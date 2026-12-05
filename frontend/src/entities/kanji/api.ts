import { apiFetch } from "@/shared/api/client";

export interface VocabStudyRow {
  surface: string;
  reading: string;
  furigana?: string | null;
  gloss_id?: string | null;
  gloss_en?: string | null;
  lesson?: number | null;
  section_label?: string | null;
  locked: boolean;
  from_library: boolean;
}

export interface KanjiStudyResponse {
  char: string;
  on_yomi: string[];
  kun_yomi: string[];
  primary_reading?: string | null;
  meaning_id?: string | null;
  meaning_en?: string | null;
  strokes?: number | null;
  rows: VocabStudyRow[];
}

export interface SampleWord {
  surface: string;
  reading: string;
  /** Server-authored, spaced word-by-word romaji (backend/docs/31 §7.5). */
  romaji?: string | null;
  gloss: string;
  icon: string;
}

export interface SampleSentence {
  ja: string;
  furigana?: string | null;
  /** Server-authored, spaced + sentence-cased romaji (backend/docs/31 §7.5). */
  romaji?: string | null;
  gloss: string;
  icon: string;
}

export interface KanjiExplainResponse {
  char: string;
  reading_hint: string;
  speak_text: string;
  speak_label?: string | null;
  headline: string;
  meaning_summary: string;
  mnemonic: string;
  reading_guide: string;
  strokes?: number | null;
  sample_words: SampleWord[];
  sample_sentences: SampleSentence[];
  explanation?: string;
  usage_notes?: string | null;
  examples: { ja: string; furigana?: string | null; gloss_id?: string | null; gloss_en?: string | null }[];
  grounded: boolean;
  cached: boolean;
}

export function fetchKanjiStudy(char: string): Promise<KanjiStudyResponse> {
  return apiFetch<KanjiStudyResponse>(`/kanji/${encodeURIComponent(char)}/study`);
}

export function fetchKanjiExplain(char: string, uiLang: string): Promise<KanjiExplainResponse> {
  return apiFetch<KanjiExplainResponse>(`/kanji/${encodeURIComponent(char)}/explain`, {
    method: "POST",
    body: JSON.stringify({ ui_lang: uiLang }),
  });
}

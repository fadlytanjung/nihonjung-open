/** SRS card types — mirrors api-contract §7 (snake_case wire). */

export interface KanjiExample {
  ja: string;
  furigana?: string | null;
  gloss_id?: string | null;
  gloss_en?: string | null;
}

export interface KanjiFront {
  char: string;
  prompt?: string;
}

export interface KanjiBack {
  char: string;
  on_yomi: string[];
  kun_yomi: string[];
  primary_reading?: string | null;
  meaning_id?: string | null;
  meaning_en?: string | null;
  mnemonic?: string | null;
  strokes?: number | null;
  examples: KanjiExample[];
}

export interface DueCard {
  id: string;
  card_type: string;
  ref_id: string;
  due: string;
  front: KanjiFront;
  back: KanjiBack;
  fsrs_state: Record<string, unknown>;
}

export interface DueResponse {
  items: DueCard[];
  total_due: number;
  deck_size: number;
  session?: SessionMeta | null; // only set by /srs/due/personalized
}

/** Frozen daily-session pointer — lets the client resume the same set at the right card. */
export interface SessionMeta {
  id: string;
  completed: number; // frozen cards already reviewed this session (the resume index)
  total: number; // number of cards in the frozen set
}

export interface ReviewRequest {
  card_id: string;
  rating: 1 | 2 | 3 | 4;
  reviewed_at: string;
  mode?: "recognition" | "production" | "spoken";
  spoken_reading?: string;
  production_answer?: string;
  production_correct?: boolean;
}

export interface ReviewResponse {
  card_id: string;
  next_due: string;
  fsrs_state: Record<string, unknown>;
  spoken_correct?: boolean | null;
}

export interface BootstrapResponse {
  created: number;
  deck_size: number;
}

export type FsrsRating = 1 | 2 | 3 | 4;

/** Map FSRS stability → mastery petals 0..5 (tune with real data later). */
export function masteryTier(fsrsState: Record<string, unknown>): number {
  const stability = Number(fsrsState.stability ?? 0);
  if (stability <= 0) return 0;
  if (stability < 1) return 1;
  if (stability < 7) return 2;
  if (stability < 21) return 3;
  if (stability < 60) return 4;
  return 5;
}

import * as wanakana from "wanakana";

/**
 * The pure half of the candidate bar (spec 003): which part of the field is being converted,
 * what can be offered without the server, and how a chosen candidate is spliced in.
 */
export interface ImeCandidate {
  /** What replaces the typed kana, e.g. 学生 or コーヒー. */
  surface: string;
  /** The hiragana it stands for. */
  reading: string;
  /** How many trailing characters of the field the surface replaces. */
  replace: number;
}

export const MAX_QUERY = 24;

// Starts with a hiragana: a leading ー belongs to the katakana word before it (コーヒー|をのみ).
const TRAILING_HIRAGANA = /[ぁ-ゖ][ぁ-ゖー]*$/;

/**
 * The hiragana typed since the last conversion — the text candidates are computed for. Empty
 * when the field ends with anything else (an unfinished romaji letter, a kanji, a space), so
 * the bar stays quiet until there is something to convert.
 */
export function trailingKana(value: string): string {
  const run = TRAILING_HIRAGANA.exec(value)?.[0] ?? "";
  return run.slice(-MAX_QUERY);
}

/** Candidates that need no request: the katakana spelling of the trailing kana. */
export function localCandidates(kana: string): ImeCandidate[] {
  if (!kana) return [];
  const katakana = wanakana.toKatakana(kana);
  if (katakana === kana) return [];
  return [{ surface: katakana, reading: kana, replace: kana.length }];
}

export function applyCandidate(value: string, candidate: ImeCandidate): string {
  const cut = Math.min(Math.max(candidate.replace, 0), value.length);
  return value.slice(0, value.length - cut) + candidate.surface;
}

/**
 * The field's text as a reading: every chosen candidate turned back into the kana it stands
 * for. Used where the answer *is* a reading (kanji recall), so that picking 何 for なに still
 * submits なに. A surface the learner has since edited away is simply not found and left alone.
 */
export function toReading(value: string, picks: readonly ImeCandidate[]): string {
  const bySurface = [...picks].sort((a, b) => b.surface.length - a.surface.length);
  let out = value;
  for (const pick of bySurface) out = out.split(pick.surface).join(pick.reading);
  return out;
}

/** Candidates that would give away or confirm the kanji on the card are not offered. */
export function withoutChar(candidates: ImeCandidate[], char: string | undefined): ImeCandidate[] {
  return char ? candidates.filter((c) => !c.surface.includes(char)) : candidates;
}

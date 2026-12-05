import * as wanakana from "wanakana";

export type SpeechAnswerResult =
  | { ok: true; answer: string }
  | { ok: false; reason: "empty" | "echoed_kanji"; heard: string };

const CJK = /[一-鿿㐀-䶿]/;
// STT punctuation/separators to drop ("いま。" → "いま"); keeps the long-vowel mark ー.
const PUNCT = /[\s・·。、，．！？!?,.…〜～「」『』（）()【】［］]/g;

/**
 * Normalize browser STT for kanji reading recall.
 *
 * ja-JP Web Speech API converts speech to written Japanese — "なに" becomes "何".
 * Two cases:
 *   1. STT returned the exact prompt kanji (e.g. user said "なに", STT returned "何").
 *      The user clearly said the correct reading — pass it through. Backend accepts it
 *      via the spoken-echo path in srs_service.check_production.
 *   2. STT returned a *different* kanji (e.g. user murmured "どく" for a different card).
 *      That's genuinely ambiguous — show the echo hint.
 * Romaji/katakana are converted to hiragana as before.
 */
export function normalizeSpeechAnswer(transcript: string, kanjiChar: string): SpeechAnswerResult {
  const heard = transcript.replace(PUNCT, "").trim();
  if (!heard) return { ok: false, reason: "empty", heard: "" };

  // Case 1: STT echoed the exact prompt kanji — user said the reading correctly.
  if (heard === kanjiChar) {
    return { ok: true, answer: heard };
  }

  // Case 2: transcript contains any other kanji — STT returned a word form, not a reading.
  if (CJK.test(heard)) {
    return { ok: false, reason: "echoed_kanji", heard };
  }

  const answer = wanakana.toHiragana(heard, { IMEMode: false });
  if (!answer) return { ok: false, reason: "empty", heard };

  return { ok: true, answer };
}

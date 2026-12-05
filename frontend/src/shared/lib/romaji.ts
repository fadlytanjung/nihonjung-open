import * as wanakana from "wanakana";

/** Hiragana/katakana → Hepburn-style romaji for learners new to kana. */
export function toRomaji(text: string): string {
  const trimmed = (text || "").trim();
  if (!trimmed) return "";
  const hira = wanakana.toHiragana(trimmed);
  const romaji = wanakana.toRomaji(hira);
  return romaji || trimmed;
}

function sentenceCase(s: string): string {
  return s ? s.charAt(0).toUpperCase() + s.slice(1) : s;
}

/**
 * Word-by-word, spaced romaji for multi-word kana strings.
 *
 * wanakana has no word boundaries, so a run-on sentence comes out unreadable
 * ("からだをたいせつにしてください" → "karadaotaisetsunishitekudasai"). The backend
 * authors a correctly-spaced `romaji` for sample words/sentences (see backend/docs/31 §7.5)
 * and the client renders that verbatim. This is the FALLBACK for when the field is missing:
 * it splits on any spaces/middle-dots already present and sentence-cases the result.
 * For a single word it equals toRomaji(); for a pre-spaced reading it preserves the words.
 */
export function spacedRomaji(kana: string, serverRomaji?: string | null): string {
  if (serverRomaji && serverRomaji.trim()) return serverRomaji.trim();
  const k = (kana || "").trim();
  if (!k) return "";
  const segments = k.split(/[\s　・·]+/).filter(Boolean);
  const romaji = segments.map((seg) => toRomaji(seg)).join(" ").trim();
  return sentenceCase(romaji || k);
}

/** Display: ふべん (fuben) or フベン (fuben) */
export function kanaWithRomaji(kana: string, serverRomaji?: string | null): string {
  const k = (kana || "").trim();
  if (!k) return "";
  const romaji = spacedRomaji(k, serverRomaji);
  if (!romaji || romaji.toLowerCase() === k.toLowerCase()) return k;
  return `${k} (${romaji})`;
}

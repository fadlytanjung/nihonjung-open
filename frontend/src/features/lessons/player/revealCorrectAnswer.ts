import type { AnswerResult } from "@/entities/lessons/types";

interface ExpectedReveal {
  option?: string | null;
  ja?: string | null;
  romaji?: string | null;
  answer_set?: string[];
  order?: number[] | null;
  tokens?: string[];
  expected?: string | null;
}

export interface RevealedAnswer {
  ja: string | null;
  romaji: string | null;
}

function pickByOrder(order: number[], items: string[], joiner = ""): string | null {
  if (!order.length || !items.length) return null;
  const picked = order.map((i) => (Number.isInteger(i) && i >= 0 && i < items.length ? items[i] : null));
  if (picked.some((p) => p == null)) return null;
  return picked.join(joiner);
}

/** Derive the Japanese (+ romaji) correct answer from `AnswerResult` for the wrong-answer banner. */
export function revealCorrectAnswer(result: AnswerResult): RevealedAnswer {
  const exp = (result.expected ?? null) as ExpectedReveal | null;
  const meta = result.explain_meta;
  const fallback = { ja: result.ja, romaji: result.romaji };

  if (!exp) return fallback;

  const accepted = exp.answer_set?.filter(Boolean);
  if (accepted?.length) {
    return { ja: accepted.join(" / "), romaji: exp.romaji ?? result.romaji };
  }
  if (exp.option) return { ja: exp.option, romaji: exp.romaji ?? result.romaji };
  if (exp.expected) return { ja: exp.expected, romaji: exp.romaji ?? result.romaji };

  const tokens = exp.tokens ?? meta?.tokens ?? [];
  const order = exp.order;
  if (order?.length && tokens.length) {
    const ja = pickByOrder(order, tokens);
    // `meta.tokens`/`token_romaji` already arrive in reading order (server-aligned with the answer
    // key), so join the romaji directly — do NOT re-apply `order`, which indexes the *scrambled*
    // bank and would shuffle an already-ordered romaji line ("okashi no ka sono wa desu dare").
    const romaji =
      meta?.token_romaji?.length && meta.token_romaji.length === (meta.tokens?.length ?? 0)
        ? meta.token_romaji.join(" ")
        : (exp.romaji ?? result.romaji);
    if (ja) return { ja, romaji };
  }

  if (exp.ja) return { ja: exp.ja, romaji: exp.romaji ?? result.romaji };
  return fallback;
}

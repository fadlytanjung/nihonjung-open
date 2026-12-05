export type Level = "beginner" | "developing" | "confident";

export type TutorStatus =
  | "idle"
  | "connecting"
  | "listening"
  | "thinking"
  | "speaking"
  | "blocked"
  | "recap"
  | "error";

export interface TutorTurn {
  id: string;
  role: "learner" | "tutor";
  text: string;
  /** Hepburn romaji of a tutor line (server-authored; reliable across kanji). */
  romaji?: string | null;
  /** Plain-English meaning of a tutor line (comprehension helper, beginner-friendly). */
  replyEn?: string | null;
}

export interface Scaffold {
  want: string;
  sayJa: string;
  romaji: string;
}

export interface Correction {
  original: string;
  fixed: string;
  note: string;
  tag: string;
}

export interface Recap {
  wins: string[];
  /** Concrete, encouraging things to work on next time (server evaluation, grounded in errors). */
  improve: string[];
  /** One short, actionable phrase/pattern to practice — the single takeaway. */
  tip: string;
  corrections: Correction[];
  minutes: number;
}

export type Pace = "slower" | "faster";

/** A scenario in the entry sheet (from GET /tutor/scenarios). */
export interface Scenario {
  id: string;
  title_id: string;
  title_en: string;
  lesson: number | null;
}

/** What the entry sheet hands to `start`. scenarioId null → free talk. */
export interface EntryChoice {
  scenarioId: string | null;
  lesson?: number | null;
  selfReport?: Level | null;
}

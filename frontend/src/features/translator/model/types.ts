export type Side = "user" | "counterpart";

export type TurnStatus =
  | "connecting"
  | "idle"
  | "listening"
  | "thinking"
  | "speaking"
  | "blocked"
  | "error";

export interface TranslatorTurn {
  id: string;
  side: Side;
  sourceLang: string;
  sourceText: string;
  targetLang: string;
  translatedText: string;
  romaji: string | null;
  /** Stored spoken translation (signed GCS URL) for replaying a turn loaded from history. Live
      turns play from an in-memory buffer instead and leave this undefined. */
  audioUrl?: string | null;
}

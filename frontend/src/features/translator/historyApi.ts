import { apiFetch } from "@/shared/api/client";
import type { TurnRecordWire } from "@/shared/api/translatorWs";

interface TranslatorHistory {
  session_id: string;
  turns: TurnRecordWire[];
}

/**
 * Replay a saved conversation thread's transcript over REST (so it survives a hard reload and
 * benefits from the api client's token refresh) — independent of the live WS.
 */
export function fetchTranslatorHistory(sessionId: string): Promise<TranslatorHistory> {
  return apiFetch<TranslatorHistory>(`/translator/sessions/${encodeURIComponent(sessionId)}`);
}

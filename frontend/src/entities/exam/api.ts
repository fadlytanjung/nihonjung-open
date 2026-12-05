import { apiFetch, apiFetchBlob } from "@/shared/api/client";

import type {
  AnswerResponse,
  ExamMode,
  ExamSession,
  HistoryItem,
  Prediction,
  ReviewItem,
} from "./types";

const post = (body?: unknown) => ({ method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });

/** `/exam/*` — backend/docs/10 §8c. Every call answers 403 `exam_not_enabled` without access. */
export const examApi = {
  history(limit = 10): Promise<{ items: HistoryItem[] }> {
    return apiFetch(`/exam/sessions?limit=${limit}`);
  },
  start(mode: ExamMode, scope?: string): Promise<ExamSession> {
    return apiFetch(`/exam/sessions`, post({ mode, scope: scope ?? null }));
  },
  get(id: string): Promise<ExamSession> {
    return apiFetch(`/exam/sessions/${id}`);
  },
  answer(id: string, index: number, choice: number | null): Promise<AnswerResponse> {
    return apiFetch(`/exam/sessions/${id}/answers`, { method: "PUT", body: JSON.stringify({ index, choice }) });
  },
  closeSection(id: string, n: number): Promise<ExamSession> {
    return apiFetch(`/exam/sessions/${id}/sections/${n}/close`, post());
  },
  openSection(id: string, n: number): Promise<ExamSession> {
    return apiFetch(`/exam/sessions/${id}/sections/${n}/open`, post());
  },
  submit(id: string): Promise<ExamSession> {
    return apiFetch(`/exam/sessions/${id}/submit`, post());
  },
  /** One spoken line of a choukai item (mp3). 503 when TTS is off → show the transcript. */
  audio(id: string, index: number, line: number): Promise<Blob> {
    return apiFetchBlob(`/exam/sessions/${id}/items/${index}/audio/${line}`);
  },
  prediction(): Promise<Prediction> {
    return apiFetch(`/exam/prediction`);
  },
  review(): Promise<{ items: ReviewItem[] }> {
    return apiFetch(`/exam/review`);
  },
};

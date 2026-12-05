import { apiFetch, apiFetchBlob } from "@/shared/api/client";

import type {
  AnswerRequest,
  AnswerResult,
  FeedbackRequest,
  LessonPath,
  LessonSession,
} from "./types";

const j = (body: unknown) => ({ method: "POST", body: JSON.stringify(body) });

export const lessonsApi = {
  /** The chapter trail + per-user progress (path screen, FE 31). */
  path(lang: string): Promise<LessonPath> {
    return apiFetch<LessonPath>(`/lessons/path?lang=${encodeURIComponent(lang)}`);
  },
  /** Start/resume a lesson PART. `part` omitted → the current (first not-done) part. */
  session(chapterId: string, lang: string, part?: number): Promise<LessonSession> {
    const q = part != null ? `&part=${part}` : "";
    return apiFetch<LessonSession>(
      `/lessons/chapters/${chapterId}?lang=${encodeURIComponent(lang)}${q}`,
    );
  },
  answer(exerciseId: string, body: AnswerRequest): Promise<AnswerResult> {
    return apiFetch<AnswerResult>(`/lessons/exercises/${exerciseId}/answer`, j(body));
  },
  feedback(exerciseId: string, body: FeedbackRequest): Promise<{ status: string }> {
    return apiFetch<{ status: string }>(`/lessons/exercises/${exerciseId}/feedback`, j(body));
  },
  /** Fetch a cached TTS clip (auth header needed → blob, not a bare <audio src>). 404 when none. */
  audio(assetId: string): Promise<Blob> {
    return apiFetchBlob(`/lessons/audio/${assetId}`);
  },
  /** TTS for an exercise's full sentence in reading order. listen_choose plays this — the server
   * rebuilds the real sentence from the (server-only) answer key, so we never voice shuffled tiles. */
  exerciseAudio(exerciseId: string): Promise<Blob> {
    return apiFetchBlob(`/lessons/exercises/${exerciseId}/audio`);
  },
  /** On-demand TTS for a JA phrase in the Frieren voice (cached server-side). */
  tts(text: string): Promise<Blob> {
    return apiFetchBlob(`/lessons/tts?text=${encodeURIComponent(text)}`);
  },
};

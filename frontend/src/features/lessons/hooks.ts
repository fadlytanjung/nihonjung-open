import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { lessonsApi } from "@/entities/lessons/api";
import type {
  AnswerRequest,
  AnswerResult,
  FeedbackRequest,
} from "@/entities/lessons/types";
import { meQueryKey } from "@/entities/user/useMe";
import { useLang } from "@/shared/i18n";

/** The chapter trail (FE 31). Server-authoritative state/progress; persisted by the query cache. */
export function useLessonsPath() {
  const lang = useLang();
  return useQuery({
    queryKey: ["lessons", "path", lang],
    queryFn: () => lessonsApi.path(lang),
    staleTime: 30_000,
  });
}

/** A frozen lesson part (FE 32). `part` omitted → the current part; resumes the same set on reload. */
export function useLessonSession(chapterId: string, part?: number) {
  const lang = useLang();
  return useQuery({
    queryKey: ["lessons", "session", chapterId, part ?? "current", lang],
    queryFn: () => lessonsApi.session(chapterId, lang, part),
    staleTime: 0,
    gcTime: 0,
    refetchOnWindowFocus: false,
  });
}

export function useAnswerExercise() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { exerciseId: string; body: AnswerRequest }) =>
      lessonsApi.answer(v.exerciseId, v.body),
    onSuccess: (r: AnswerResult) => {
      // Completing a part advances progress + lights the 🔥 server-side → refresh path + /me.
      if (r.part_done) {
        void qc.invalidateQueries({ queryKey: ["lessons", "path"] });
        void qc.invalidateQueries({ queryKey: meQueryKey });
      }
    },
  });
}

export function useReportExercise() {
  return useMutation({
    mutationFn: (v: { exerciseId: string; body: FeedbackRequest }) =>
      lessonsApi.feedback(v.exerciseId, v.body),
  });
}

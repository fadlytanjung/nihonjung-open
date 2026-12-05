import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { examApi } from "./api";
import type { ExamMode, ExamSession } from "./types";

export const examKeys = {
  all: ["exam"] as const,
  history: ["exam", "history"] as const,
  prediction: ["exam", "prediction"] as const,
  review: ["exam", "review"] as const,
  session: (id: string) => ["exam", "session", id] as const,
};

export function useExamHistory() {
  return useQuery({ queryKey: examKeys.history, queryFn: () => examApi.history(10) });
}

export function useExamPrediction() {
  return useQuery({ queryKey: examKeys.prediction, queryFn: examApi.prediction });
}

export function useExamReview() {
  return useQuery({ queryKey: examKeys.review, queryFn: examApi.review });
}

export function useExamSession(id: string | undefined) {
  return useQuery({
    queryKey: examKeys.session(id ?? ""),
    queryFn: () => examApi.get(id as string),
    enabled: !!id,
    refetchOnWindowFocus: false,
  });
}

export function useStartExam() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ mode, scope }: { mode: ExamMode; scope?: string }) => examApi.start(mode, scope),
    onSuccess: (s) => {
      qc.setQueryData(examKeys.session(s.id), s);
      void qc.invalidateQueries({ queryKey: examKeys.history });
    },
  });
}

/** After a section change or submit, the session payload replaces the cache; the summaries refetch. */
export function useSessionUpdate() {
  const qc = useQueryClient();
  return (s: ExamSession) => {
    qc.setQueryData(examKeys.session(s.id), s);
    if (s.status === "submitted") {
      void qc.invalidateQueries({ queryKey: examKeys.history });
      void qc.invalidateQueries({ queryKey: examKeys.prediction });
      void qc.invalidateQueries({ queryKey: examKeys.review });
    }
  };
}

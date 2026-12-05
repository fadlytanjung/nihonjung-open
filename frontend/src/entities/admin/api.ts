import { apiFetch } from "@/shared/api/client";

import type {
  AdminUsagePage,
  BackfillEvidenceResult,
  ChapterAdmin,
  ChapterMaterial,
  ExerciseAdmin,
  ExerciseEvidence,
  FeedbackReport,
  GenerationRun,
  Page,
  ProcessOut,
  Revision,
  SignedUrl,
  SliceSpec,
  SourceAdmin,
  StagedOriginal,
  StagedUpload,
} from "./types";

export interface GenerateParams {
  counts_by_type: Record<string, number>;
  langs?: string[] | null;
  audio?: boolean;
  level?: string;
  mode?: "topup" | "rebuild";
}

export interface ProcessBody {
  slices?: SliceSpec[];
  reference?: boolean;
  level?: string;
  source_lang?: string | null;
  translate_to?: string[];
}

const j = (body: unknown) => ({ body: JSON.stringify(body) });
const qs = (o: Record<string, string | number | undefined>) =>
  "?" + Object.entries(o).filter(([, v]) => v !== undefined && v !== "")
    .map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`).join("&");

export const adminApi = {
  // upload-once + slice
  stageUpload(file: File): Promise<StagedUpload> {
    const fd = new FormData();
    fd.append("file", file);
    return apiFetch<StagedUpload>("/admin/uploads", { method: "POST", body: fd });
  },
  processUpload(uploadId: string, body: ProcessBody): Promise<ProcessOut> {
    return apiFetch<ProcessOut>(`/admin/uploads/${uploadId}/process`, { method: "POST", ...j(body) });
  },
  listUploads(p: { q?: string; limit: number; offset: number }): Promise<Page<StagedOriginal>> {
    return apiFetch<Page<StagedOriginal>>("/admin/uploads" + qs(p));
  },

  // sources (paginated + search), payload backfill, signed url
  listSources(
    p: { q?: string; file_type?: string; limit: number; offset: number },
  ): Promise<Page<SourceAdmin>> {
    return apiFetch<Page<SourceAdmin>>("/admin/sources" + qs(p));
  },
  getSource(sourceId: string): Promise<SourceAdmin> {
    return apiFetch<SourceAdmin>(`/admin/sources/${sourceId}`);
  },
  /** Re-run parse → embed for an existing material source (e.g. after Gemini 429). No re-upload. */
  reingestSource(sourceId: string): Promise<SourceAdmin> {
    return apiFetch<SourceAdmin>(`/admin/sources/${sourceId}/reingest`, { method: "POST" });
  },
  setSourcePayload(
    sourceId: string, body: { lesson?: number; jlpt?: string },
  ): Promise<{ updated_points: number }> {
    return apiFetch<{ updated_points: number }>(`/admin/sources/${sourceId}/payload`, { method: "POST", ...j(body) });
  },
  sourceSignedUrl(sourceId: string): Promise<SignedUrl> {
    return apiFetch<SignedUrl>(`/admin/sources/${sourceId}/signed-url`);
  },

  // chapters + generation
  listChapters(): Promise<ChapterAdmin[]> {
    return apiFetch<ChapterAdmin[]>("/admin/chapters");
  },
  getChapter(chapterId: string): Promise<ChapterAdmin> {
    return apiFetch<ChapterAdmin>(`/admin/chapters/${chapterId}`);
  },
  registerChapter(body: {
    level: string; chapter_no: number; title_id?: string | null; title_en?: string | null;
  }): Promise<ChapterAdmin> {
    return apiFetch<ChapterAdmin>("/admin/chapters", { method: "POST", ...j(body) });
  },
  autofillChapterTitleEn(chapterId: string): Promise<ChapterAdmin> {
    return apiFetch<ChapterAdmin>(`/admin/chapters/${chapterId}/autofill-title-en`, { method: "POST" });
  },
  publishChapter(chapterId: string): Promise<ChapterAdmin> {
    return apiFetch<ChapterAdmin>(`/admin/chapters/${chapterId}/publish`, { method: "POST" });
  },
  unpublishChapter(chapterId: string): Promise<ChapterAdmin> {
    return apiFetch<ChapterAdmin>(`/admin/chapters/${chapterId}/unpublish`, { method: "POST" });
  },
  generate(chapterId: string, params: GenerateParams): Promise<GenerationRun> {
    return apiFetch<GenerationRun>(`/admin/chapters/${chapterId}/generate`, { method: "POST", ...j(params) });
  },
  listRuns(chapterId: string): Promise<GenerationRun[]> {
    return apiFetch<GenerationRun[]>(`/admin/chapters/${chapterId}/runs`);
  },
  chapterMaterial(chapterId: string): Promise<ChapterMaterial> {
    return apiFetch<ChapterMaterial>(`/admin/chapters/${chapterId}/material`);
  },
  backfillEvidence(chapterId: string): Promise<BackfillEvidenceResult> {
    return apiFetch<BackfillEvidenceResult>(
      `/admin/chapters/${chapterId}/backfill-evidence`,
      { method: "POST" },
    );
  },

  // bank review + improvement (exercises paginated + search)
  listExercises(
    chapterId: string, p: { status?: string; q?: string; limit: number; offset: number },
  ): Promise<Page<ExerciseAdmin>> {
    return apiFetch<Page<ExerciseAdmin>>(`/admin/chapters/${chapterId}/exercises` + qs(p));
  },
  listRevisions(exerciseId: string): Promise<Revision[]> {
    return apiFetch<Revision[]>(`/admin/exercises/${exerciseId}/revisions`);
  },
  improve(exerciseId: string, instruction: string, regenerate: string[]): Promise<Revision> {
    return apiFetch<Revision>(`/admin/exercises/${exerciseId}/improve`, { method: "POST", ...j({ instruction, regenerate }) });
  },
  approveRevision(revisionId: string): Promise<Revision> {
    return apiFetch<Revision>(`/admin/exercises/revisions/${revisionId}/approve`, { method: "POST" });
  },
  rejectRevision(revisionId: string, note?: string): Promise<Revision> {
    return apiFetch<Revision>(`/admin/exercises/revisions/${revisionId}/reject`, { method: "POST", ...j({ note }) });
  },

  // learner feedback queue (doc 41)
  listFeedback(p: {
    status?: string; chapter_id?: string; reason?: string; limit: number; offset: number;
  }): Promise<Page<FeedbackReport>> {
    return apiFetch<Page<FeedbackReport>>("/admin/feedback" + qs(p));
  },
  validateFeedback(feedbackId: string, valid: boolean, note?: string): Promise<FeedbackReport> {
    return apiFetch<FeedbackReport>(`/admin/feedback/${feedbackId}/validate`, {
      method: "POST", ...j({ valid, note }),
    });
  },
  resolveFeedback(feedbackId: string): Promise<FeedbackReport> {
    return apiFetch<FeedbackReport>(`/admin/feedback/${feedbackId}/resolve`, { method: "POST" });
  },
  exerciseEvidence(exerciseId: string): Promise<ExerciseEvidence> {
    return apiFetch<ExerciseEvidence>(`/admin/exercises/${exerciseId}/evidence`);
  },

  listUsage(p: {
    from?: string;
    to?: string;
    user_id?: string;
    q?: string;
    limit: number;
    offset: number;
  }): Promise<AdminUsagePage> {
    return apiFetch<AdminUsagePage>("/admin/usage" + qs(p));
  },
};

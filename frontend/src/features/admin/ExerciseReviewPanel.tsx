import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { adminApi } from "@/entities/admin/api";
import type { ExerciseAdmin } from "@/entities/admin/types";
import { Button } from "@/shared/ui/Button";

import { ExercisePreview } from "./ExercisePreview";

const REASON_LABEL: Record<string, string> = {
  wrong_answer: "Jawaban salah",
  bad_audio: "Audio buruk",
  typo: "Typo",
  unclear: "Tidak jelas",
  other: "Lainnya",
};

function feedbackInstruction(reason: string | null, comment: string | null): string {
  const parts = [
    reason ? `Learner report (${REASON_LABEL[reason] ?? reason})` : "Learner report",
    comment?.trim(),
  ].filter(Boolean);
  return parts.join(": ");
}

/** Mirror backend early-exit: only fetch/show when Qdrant lookup can return chunks. */
function mayHaveEvidence(ex: Pick<ExerciseAdmin, "evidence_chunk_ids" | "source_id" | "page">): boolean {
  if (ex.evidence_chunk_ids.length > 0) return true;
  return ex.source_id != null && ex.page != null;
}

/** Shared admin review panel: material evidence + AI improve (approve/reject). */
export function ExerciseReviewPanel({
  ex,
  initialInstruction = "",
  improveEnabled = true,
  improveCompleted = false,
  allowRepeatImprove = false,
  onChanged,
  onApproved,
}: {
  ex: ExerciseAdmin;
  initialInstruction?: string;
  /** When false, evidence is shown but AI improve is locked (doc 41 §1 gate). */
  improveEnabled?: boolean;
  /** Parent-detected fixed state (applied revision / exercise no longer flagged). */
  improveCompleted?: boolean;
  /** Chapter detail: allow multiple improve cycles after prior fixes (feedback queue unchanged). */
  allowRepeatImprove?: boolean;
  onChanged?: () => void;
  /** Fired once a proposed revision is approved — parent can force-close the modal. */
  onApproved?: () => void;
}) {
  const qc = useQueryClient();
  const [instruction, setInstruction] = useState(initialInstruction);
  const [improveDone, setImproveDone] = useState(improveCompleted);
  const revKey = ["admin", "rev", ex.id] as const;
  const evidenceKey = ["admin", "evidence", ex.id] as const;
  const showEvidence = mayHaveEvidence(ex);
  const revisions = useQuery({ queryKey: revKey, queryFn: () => adminApi.listRevisions(ex.id) });
  const evidence = useQuery({
    queryKey: evidenceKey,
    queryFn: () => adminApi.exerciseEvidence(ex.id),
    enabled: showEvidence,
  });

  useEffect(() => {
    setInstruction(initialInstruction || "");
  }, [initialInstruction, ex.id]);

  useEffect(() => {
    setImproveDone(improveCompleted);
  }, [improveCompleted, ex.id]);

  const refreshRev = () => void qc.invalidateQueries({ queryKey: revKey });

  const improve = useMutation({
    mutationFn: () => adminApi.improve(ex.id, instruction, ["content", "grading", "explanation"]),
    onSuccess: () => { refreshRev(); onChanged?.(); },
  });
  const approve = useMutation({
    mutationFn: (id: string) => adminApi.approveRevision(id),
    onSuccess: () => {
      refreshRev();
      if (!allowRepeatImprove) setImproveDone(true);
      onApproved?.();
      onChanged?.();
    },
  });
  const reject = useMutation({
    mutationFn: (id: string) => adminApi.rejectRevision(id),
    onSuccess: refreshRev,
  });

  const pending = revisions.data?.filter((r) => r.status === "proposed") ?? [];
  const appliedFix = revisions.data?.some((r) => r.status === "applied") ?? false;
  const alreadyFixed = allowRepeatImprove
    ? false
    : improveCompleted || improveDone || appliedFix;
  const statusLoading = improveEnabled && revisions.isLoading;
  const canPropose = improveEnabled
    && !alreadyFixed
    && !statusLoading
    && pending.length === 0;

  return (
    <div className="space-y-3 text-sm">
      <ExercisePreview ex={ex} />
      <Pre label="content" value={ex.content} />
      <Pre label="grading (admin only)" value={ex.grading} />
      {ex.explanation_id && (
        <div className="rounded-lg border border-border bg-surface-2 p-3 space-y-2">
          <p className="text-xs font-semibold uppercase tracking-wide text-text-muted">Penjelasan</p>
          <p className="text-sm leading-relaxed">{ex.explanation_id}</p>
          {ex.explanation_en ? (
            <p className="text-sm leading-relaxed text-text-muted">{ex.explanation_en}</p>
          ) : null}
          {typeof ex.content?.explain_meta === "object" && ex.content.explain_meta !== null ? (
            <p className="text-xs text-text-muted">
              explain_meta: {(ex.content.explain_meta as { token_notes?: unknown[] }).token_notes?.length ?? 0} token
              notes · {(ex.content.explain_meta as { related_vocab?: unknown[] }).related_vocab?.length ?? 0} related
            </p>
          ) : (
            <p className="text-xs text-warning">
              Belum ada explain_meta — regenerate (rebuild) untuk chip UI IMG_2805.
            </p>
          )}
        </div>
      )}

      {showEvidence && (evidence.isLoading || (evidence.data?.chunks.length ?? 0) > 0) ? (
        <div className="rounded-lg bg-surface-2 p-3">
          <p className="mb-1 text-xs font-semibold">📎 Material evidence</p>
          {evidence.isLoading ? (
            <p className="text-xs text-text-muted">Memuat chunk material…</p>
          ) : (
            <div className="max-h-48 space-y-2 overflow-y-auto">
              {(evidence.data?.chunks ?? []).map((c) => (
                <div key={c.id} className="rounded border border-border bg-surface p-2 text-xs">
                  <p className="font-semibold text-text-muted">
                    chunk {c.id.slice(0, 8)}…
                    {c.page != null ? ` · p.${c.page}` : ""}
                    {c.section_path.length ? ` · ${c.section_path.join(" › ")}` : ""}
                  </p>
                  <pre className="mt-1 whitespace-pre-wrap text-text">{c.md || "(empty)"}</pre>
                </div>
              ))}
            </div>
          )}
        </div>
      ) : null}

      <div className="rounded-lg bg-surface-2 p-3">
        <p className="mb-1 text-xs font-semibold">✨ AI improve (usul → approve/reject)</p>
        {alreadyFixed ? (
          <div className="rounded-lg border border-success/30 bg-success/10 p-3">
            <p className="font-semibold text-success">✓ Perbaikan diterapkan</p>
            <p className="mt-1 text-xs text-text-muted">
              {improveDone && !improveCompleted
                ? "Review selesai untuk laporan ini. Tutup modal untuk kembali ke antrian."
                : "Soal ini sudah diperbaiki. Tidak perlu usul baru untuk laporan yang sama."}
            </p>
          </div>
        ) : !improveEnabled ? (
          <p className="text-xs text-text-muted">
            Validasi laporan learner dulu untuk flag soal dan unlock AI improve.
          </p>
        ) : statusLoading ? (
          <p className="text-xs text-text-muted">Memuat status perbaikan…</p>
        ) : pending.length > 0 ? (
          <>
            <p className="mb-2 text-xs text-text-muted">Usulan menunggu keputusan — approve atau reject dulu.</p>
            {pending.map((r) => (
              <div key={r.id} className="mt-2 rounded-lg border border-border bg-surface p-2">
                <p className="text-xs text-text-muted">Usulan v{r.version} · {r.instruction}</p>
                <pre className="my-1 max-h-48 overflow-auto text-xs">{JSON.stringify(r.snapshot, null, 2)}</pre>
                <div className="flex gap-2">
                  <Button size="sm" variant="success" onClick={() => approve.mutate(r.id)} loading={approve.isPending}>Approve</Button>
                  <Button size="sm" variant="ghost" onClick={() => reject.mutate(r.id)} loading={reject.isPending}>Reject</Button>
                </div>
              </div>
            ))}
          </>
        ) : (
          <>
            <textarea
              value={instruction}
              onChange={(e) => setInstruction(e.target.value)}
              placeholder="Apa yang salah? mis. bacaan kun salah; perbaiki jawaban + penjelasan"
              className="mb-2 h-24 w-full rounded-lg border border-border bg-surface px-3 py-2"
              disabled={!canPropose}
            />
            <Button
              size="sm"
              onClick={() => improve.mutate()}
              loading={improve.isPending}
              disabled={!canPropose || !instruction.trim()}
            >
              Propose fix
            </Button>
            {improve.isError && <p className="mt-1 text-xs text-error">{String(improve.error)}</p>}
          </>
        )}
      </div>
    </div>
  );
}

export { feedbackInstruction, REASON_LABEL };

function Pre({ label, value }: { label: string; value: unknown }) {
  return (
    <div>
      <p className="text-xs font-semibold text-text-muted">{label}</p>
      <pre className="max-h-60 overflow-auto rounded-lg bg-surface-2 p-2 text-xs">{JSON.stringify(value, null, 2)}</pre>
    </div>
  );
}

export function feedbackToExercise(ex: {
  id: string; chapter_id: string; type: string; position: number;
  content: Record<string, unknown>; grading: Record<string, unknown>;
  explanation_id: string | null; explanation_en: string | null; explanation_romaji: string | null;
  evidence_chunk_ids: string[]; source_id: string | null; page: number | null; status: string;
  edited?: boolean;
}): ExerciseAdmin {
  return {
    id: ex.id,
    chapter_id: ex.chapter_id,
    type: ex.type,
    skill: "vocab",
    difficulty: 2,
    position: ex.position,
    content: ex.content,
    grading: ex.grading,
    explanation_id: ex.explanation_id,
    explanation_en: ex.explanation_en,
    explanation_romaji: ex.explanation_romaji,
    evidence_chunk_ids: ex.evidence_chunk_ids,
    source_id: ex.source_id,
    page: ex.page,
    status: ex.status,
    edited: ex.edited ?? false,
    version: 1,
  };
}

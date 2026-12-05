import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";

import { adminApi } from "@/entities/admin/api";
import { TYPE_LABEL, type FeedbackReport } from "@/entities/admin/types";
import { cn } from "@/shared/lib/cn";
import { Button } from "@/shared/ui/Button";
import { Card } from "@/shared/ui/Card";
import { DataTable } from "@/shared/ui/DataTable";
import { Modal } from "@/shared/ui/Modal";
import { Spinner } from "@/shared/ui/Spinner";

import {
  ExerciseReviewPanel,
  REASON_LABEL,
  feedbackInstruction,
  feedbackToExercise,
} from "./ExerciseReviewPanel";

const PAGE_SIZE = 10;
const STATUSES = ["pending", "validated", "rejected", "resolved"] as const;

const EMPTY_BY_STATUS: Record<(typeof STATUSES)[number], string> = {
  pending: "Tidak ada laporan menunggu validasi.",
  validated:
    "Tidak ada laporan menunggu perbaikan. Setelah kamu approve AI improve (atau tandai selesai), laporan pindah ke tab Resolved.",
  rejected: "Tidak ada laporan ditolak.",
  resolved: "Belum ada laporan selesai.",
};

function stem(ex: FeedbackReport["exercise"]): string {
  const c = ex.content;
  return (
    (c.stem_id as string) || (c.prompt_id as string) || (c.sentence_id as string) ||
    (c.ja as string) || (c.base as string) || "(item)"
  );
}

/** Learner report validation queue → flag exercise → AI improve with material evidence (doc 33 §1.2). */
export function ReportsPage() {
  const [status, setStatus] = useState<string>("pending");
  const [page, setPage] = useState(0);
  const [search, setSearch] = useState("");
  const [review, setReview] = useState<FeedbackReport | null>(null);
  const [reviewLocked, setReviewLocked] = useState(false);

  const closeReview = () => {
    setReview(null);
    setReviewLocked(false);
  };

  const q = useQuery({
    queryKey: ["admin", "feedback", status, page],
    queryFn: () => adminApi.listFeedback({ status, limit: PAGE_SIZE, offset: page * PAGE_SIZE }),
  });

  const columns: ColumnDef<FeedbackReport>[] = [
    {
      id: "when",
      header: "Waktu",
      cell: ({ row }) => (
        <span className="text-xs text-text-muted">
          {row.original.created_at?.slice(0, 16).replace("T", " ") ?? "—"}
        </span>
      ),
    },
    {
      id: "exercise",
      header: "Soal",
      cell: ({ row }) => {
        const ex = row.original.exercise;
        return (
          <div>
            <span className="rounded bg-primary/10 px-1.5 py-0.5 text-xs font-semibold text-primary">
              {TYPE_LABEL[ex.type] ?? ex.type}
            </span>
            <p className="mt-0.5 max-w-xs truncate">{stem(ex)}</p>
            {ex.chapter_title ? (
              <p className="text-xs text-text-muted">Bab {ex.chapter_no} · {ex.chapter_title}</p>
            ) : null}
          </div>
        );
      },
    },
    {
      id: "reason",
      header: "Alasan",
      cell: ({ row }) => (
        <div className="text-sm">
          <p>{REASON_LABEL[row.original.reason ?? ""] ?? row.original.reason ?? "—"}</p>
          {row.original.comment ? (
            <p className="max-w-xs truncate text-xs text-text-muted">{row.original.comment}</p>
          ) : null}
        </div>
      ),
    },
    {
      id: "status",
      header: "Status",
      cell: ({ row }) => <StatusBadge status={row.original.status} />,
    },
    {
      id: "actions",
      header: "",
      cell: ({ row }) => (
        <Button size="sm" variant="ghost" onClick={() => { setReviewLocked(false); setReview(row.original); }}>Review</Button>
      ),
    },
  ];

  return (
    <div className="space-y-5">
      <div>
        <h1 className="font-display text-2xl font-extrabold">🏳️ Laporan learner</h1>
        <p className="text-sm text-text-muted">
          Validasi laporan sebelum AI improve. Material evidence otomatis dilampirkan ke usulan perbaikan.
        </p>
      </div>

      <div className="flex flex-wrap gap-1">
        {STATUSES.map((s) => (
          <button
            key={s}
            type="button"
            onClick={() => { setStatus(s); setPage(0); }}
            className={cn(
              "rounded-lg px-3 py-1.5 text-sm font-medium capitalize",
              status === s ? "bg-primary text-cream" : "bg-surface text-text-muted hover:text-text",
            )}
          >
            {s}
          </button>
        ))}
      </div>

      <DataTable
        columns={columns}
        data={q.data?.items ?? []}
        total={q.data?.total ?? 0}
        page={page}
        pageSize={PAGE_SIZE}
        onPageChange={setPage}
        search={search}
        onSearchChange={setSearch}
        isLoading={q.isLoading || q.isFetching}
        searchPlaceholder="Cari komentar…"
        emptyText={EMPTY_BY_STATUS[status as (typeof STATUSES)[number]] ?? "Tidak ada laporan untuk filter ini."}
      />

      <Modal
        open={!!review}
        onClose={() => { if (!reviewLocked) closeReview(); }}
        title={review ? `${TYPE_LABEL[review.exercise.type] ?? review.exercise.type} · review` : ""}
      >
        {review && (
          <FeedbackReviewModal
            item={review}
            onClose={closeReview}
            onUpdated={() => { void q.refetch(); closeReview(); }}
            onReviewComplete={() => setReviewLocked(true)}
          />
        )}
      </Modal>
    </div>
  );
}

function FeedbackReviewModal({
  item: initial,
  onClose,
  onUpdated,
  onReviewComplete,
}: {
  item: FeedbackReport;
  onClose: () => void;
  onUpdated: () => void;
  onReviewComplete?: () => void;
}) {
  const [item, setItem] = useState(initial);
  const [reviewDone, setReviewDone] = useState(false);
  const qc = useQueryClient();
  const validate = useMutation({
    mutationFn: (valid: boolean) => adminApi.validateFeedback(item.id, valid),
    onSuccess: async (updated) => {
      await qc.invalidateQueries({ queryKey: ["admin", "feedback"] });
      if (updated.status === "rejected") onUpdated();
      else setItem(updated);
    },
  });

  const ex = feedbackToExercise(item.exercise);
  const prefilled = feedbackInstruction(item.reason, item.comment);
  const readOnly = item.status === "resolved" || item.status === "rejected";

  const revQ = useQuery({
    queryKey: ["admin", "rev", ex.id],
    queryFn: () => adminApi.listRevisions(ex.id),
    enabled: !readOnly && !reviewDone,
  });
  const appliedFix = revQ.data?.some((r) => r.status === "applied") ?? false;
  const hadManualFix = appliedFix || !!ex.edited;
  // Pending: active is normal (not flagged until validate). Only skip improve if fix already shipped.
  const exerciseFixed = item.status === "pending"
    ? hadManualFix
    : hadManualFix || ex.status !== "flagged";
  const canImprove = item.status === "validated"
    && ex.status === "flagged"
    && !appliedFix
    && !revQ.isLoading;
  const improveCompleted = (item.status === "validated" || item.status === "pending")
    && exerciseFixed;

  const resolve = useMutation({
    mutationFn: () => adminApi.resolveFeedback(item.id),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["admin", "feedback"] });
      onUpdated();
    },
  });

  return (
    <div className="space-y-4">
      {reviewDone && (
        <Card padding="md" className="border border-success/30 bg-success/10">
          <p className="font-semibold text-success">Review selesai</p>
          <p className="mt-1 text-sm text-text-muted">
            Perbaikan sudah diterapkan. Tutup modal ini sebelum membuka laporan lain.
          </p>
          <Button className="mt-3" onClick={onClose}>Selesai — tutup</Button>
        </Card>
      )}

      {!reviewDone && (
        <>
          <Card padding="md" className="space-y-2 text-sm">
            <p><b>Pelapor:</b> {item.user_email ?? item.user_id.slice(0, 8)}</p>
            <p><b>Alasan:</b> {REASON_LABEL[item.reason ?? ""] ?? item.reason ?? "—"}</p>
            {item.comment ? <p><b>Komentar:</b> {item.comment}</p> : null}
            {item.exercise.page != null ? (
              <p className="text-xs text-text-muted">📎 Material · p.{item.exercise.page}</p>
            ) : null}
            {item.status === "pending" && (
              <p className="text-xs text-text-muted">
                ✉️ Terima kasih di app learner hanya mengantre laporan (<b>pending</b>) — belum diperbaiki
                otomatis. Validasi dulu, lalu AI improve jika perlu.
              </p>
            )}
            {ex.status === "archived" && (
              <p className="text-xs text-warning">⚠ Soal ini sudah diarsipkan (rebuild). Laporan merujuk versi lama.</p>
            )}
          </Card>

          {item.status === "pending" && improveCompleted ? (
            <Card padding="md" className="border border-success/30 bg-success/10 space-y-2">
              <p className="text-sm text-success">Soal sudah diperbaiki di bank — laporan bisa ditutup.</p>
              <Button onClick={() => resolve.mutate()} loading={resolve.isPending}>Tandai selesai</Button>
            </Card>
          ) : item.status === "pending" ? (
            <div className="flex flex-wrap gap-2">
              <Button
                variant="success"
                loading={validate.isPending}
                onClick={() => validate.mutate(true)}
              >
                ✓ Valid — flag & unlock improve
              </Button>
              <Button
                variant="ghost"
                loading={validate.isPending}
                onClick={() => validate.mutate(false)}
              >
                ✗ Bukan masalah
              </Button>
              <Button variant="ghost" onClick={onClose}>Tutup</Button>
            </div>
          ) : readOnly ? (
            <div className="flex flex-wrap gap-2">
              <p className="text-xs text-text-muted">Status: {item.status} — hanya baca.</p>
              <Button variant="ghost" onClick={onClose}>Tutup</Button>
            </div>
          ) : (
            <div className="flex flex-wrap items-center gap-2">
              <p className="text-xs text-text-muted">Status: {item.status}</p>
              {!canImprove && ex.status !== "flagged" ? (
                <p className="text-xs text-success">Soal sudah diperbaiki.</p>
              ) : null}
              <Button variant="ghost" onClick={onClose}>Tutup</Button>
            </div>
          )}
        </>
      )}

      {!readOnly && (item.status === "validated" || item.status === "pending") && !reviewDone && (
        <ExerciseReviewPanel
          ex={ex}
          initialInstruction={prefilled}
          improveEnabled={canImprove}
          improveCompleted={improveCompleted}
          onApproved={() => { setReviewDone(true); onReviewComplete?.(); }}
          onChanged={() => void qc.invalidateQueries({ queryKey: ["admin", "feedback"] })}
        />
      )}
    </div>
  );
}

function StatusBadge({ status }: { status: string }) {
  const tone =
    status === "pending" ? "bg-accent/15 text-text"
      : status === "validated" ? "bg-success/15 text-success"
      : "bg-surface-2 text-text-muted";
  return (
    <span className={cn("rounded-full px-2 py-0.5 text-xs font-semibold capitalize", tone)}>
      {status}
    </span>
  );
}

export function ReportsLoading() {
  return (
    <div className="flex justify-center py-10">
      <Spinner />
    </div>
  );
}

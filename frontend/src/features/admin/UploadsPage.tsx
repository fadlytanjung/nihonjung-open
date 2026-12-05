import { useState } from "react";
import { useForm, useFieldArray } from "react-hook-form";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import type { ColumnDef } from "@tanstack/react-table";

import { adminApi } from "@/entities/admin/api";
import type { ProcessOut, ProcessResultItem, StagedOriginal, StagedSlice } from "@/entities/admin/types";
import { cn } from "@/shared/lib/cn";
import { Button } from "@/shared/ui/Button";
import { Card } from "@/shared/ui/Card";
import { DataTable } from "@/shared/ui/DataTable";
import { Field, Input, onlyDigits, toNumber } from "@/shared/ui/Input";
import { Modal } from "@/shared/ui/Modal";

const ACCEPT = "application/pdf,image/png,image/jpeg,image/webp";
const PAGE_SIZE = 10;
const INGEST_DONE = new Set(["ready", "failed"]);
const MAX_SLICE_CHIPS = 3;

interface SliceForm {
  reference: boolean;
  level: string;
  slices: {
    page_from?: number; page_to?: number; chapter_no?: number;
    title_id?: string; title_en?: string;
  }[];
}

interface ActiveUpload {
  id: string;
  file_name: string;
  page_count: number | null;
}

export function UploadsPage() {
  const qc = useQueryClient();
  const [active, setActive] = useState<ActiveUpload | null>(null);
  const [result, setResult] = useState<ProcessOut | null>(null);

  const stage = useMutation({
    mutationFn: (file: File) => adminApi.stageUpload(file),
    onSuccess: (s) => {
      setActive({ id: s.upload_id, file_name: s.file_name, page_count: s.page_count });
      setResult(null);
      void qc.invalidateQueries({ queryKey: ["admin", "uploads"] });
    },
  });

  const form = useForm<SliceForm>({
    defaultValues: { reference: false, level: "N5", slices: [{ chapter_no: 1 }] },
  });
  const slices = useFieldArray({ control: form.control, name: "slices" });
  const reference = form.watch("reference");

  const process = useMutation({
    mutationFn: (v: SliceForm) =>
      adminApi.processUpload(active!.id, {
        reference: v.reference,
        level: v.level,
        slices: v.reference ? [] : v.slices.map((s) => ({
          page_from: s.page_from!, page_to: s.page_to!, chapter_no: s.chapter_no!,
          title_id: (s.title_id?.trim() || `Bab ${s.chapter_no}`),
          title_en: s.title_en?.trim() || null,
        })),
      }),
    onSuccess: (r, v) => {
      setResult(r);                                  // opens the "what's next" modal
      // background ingestion is fire-and-forget → give closure + reset for the next batch
      form.reset({ reference: false, level: v.level, slices: [{ chapter_no: 1 }] });
      // WS + per-source queries cover live status; refresh lists once (not 3 parallel storms)
      void qc.invalidateQueries({ queryKey: ["admin", "uploads"] });
      void qc.invalidateQueries({ queryKey: ["admin", "chapters"] });
    },
  });

  return (
    <div className="space-y-6">
      <h1 className="font-display text-2xl font-extrabold">Unggah &amp; Slice</h1>

      <Card padding="lg" elevated className="space-y-4">
        <div>
          <h2 className="font-display text-lg font-bold">① Upload file (sekali)</h2>
          <p className="text-sm text-text-muted">Simpan sekali, lalu bagi jadi beberapa bab di bawah.</p>
        </div>
        <Dropzone disabled={stage.isPending} onFile={(f) => stage.mutate(f)} />
        {stage.isPending && <p className="text-sm text-text-muted">Mengunggah…</p>}
        {stage.isError && <p className="text-sm text-error">{String(stage.error)}</p>}
        {active && (
          <p className="text-sm text-success">
            ✓ {active.file_name}
            {active.page_count != null ? ` · ${active.page_count} halaman` : ""}
          </p>
        )}
      </Card>

      <StagedOriginalsCard
        activeId={active?.id ?? null}
        onResume={(u) => {
          setActive({ id: u.upload_id, file_name: u.file_name, page_count: u.page_count });
          setResult(null);
        }}
      />

      {active && (
        <Card padding="lg" elevated className="space-y-4">
          <h2 className="font-display text-lg font-bold">② Bagi jadi bab — {active.file_name}</h2>
          <form onSubmit={form.handleSubmit((v) => process.mutate(v))} className="space-y-4">
            <div className="flex flex-wrap items-end gap-4">
              <div className="w-28">
                <Field label="Level"><Input {...form.register("level")} /></Field>
              </div>
              <label className="flex h-10 items-center gap-2 text-sm">
                <input type="checkbox" className="size-4" {...form.register("reference")} />
                Referensi saja (tanpa bab / soal)
              </label>
            </div>

            {!reference && (
              <div className="space-y-2">
                <div className="hidden grid-cols-[1fr_1fr_1fr_2fr_2fr_auto] gap-2 text-xs text-text-muted sm:grid">
                  <span>Halaman dari</span><span>s/d</span><span>Bab</span>
                  <span>Judul (ID)</span><span>Judul (EN)</span><span />
                </div>
                {slices.fields.map((f, i) => (
                  <div key={f.id} className="grid grid-cols-2 gap-2 sm:grid-cols-[1fr_1fr_1fr_2fr_2fr_auto]">
                    <Input inputMode="numeric" placeholder="dari" onInput={onlyDigits}
                      aria-invalid={!!form.formState.errors.slices?.[i]?.page_from}
                      {...form.register(`slices.${i}.page_from`, { required: true, setValueAs: toNumber })} />
                    <Input inputMode="numeric" placeholder="s/d" onInput={onlyDigits}
                      {...form.register(`slices.${i}.page_to`, { required: true, setValueAs: toNumber })} />
                    <Input inputMode="numeric" placeholder="Bab" onInput={onlyDigits}
                      {...form.register(`slices.${i}.chapter_no`, { required: true, setValueAs: toNumber })} />
                    <Input placeholder="Judul (ID)" {...form.register(`slices.${i}.title_id`)} />
                    <Input placeholder="Judul (EN) — opsional" {...form.register(`slices.${i}.title_en`)} />
                    <button type="button" onClick={() => slices.remove(i)}
                      className="grid size-10 place-items-center rounded-lg text-text-muted hover:bg-surface-2 hover:text-error"
                      aria-label="hapus">✕</button>
                  </div>
                ))}
                <Button type="button" variant="ghost" size="sm"
                  onClick={() => slices.append({ chapter_no: (slices.fields.length || 0) + 1 })}>
                  + slice
                </Button>
                <p className="text-xs text-text-muted">
                  Judul (EN) opsional — kosongkan untuk auto-terjemah dari Judul (ID).
                </p>
              </div>
            )}

            <Button type="submit" size="lg" loading={process.isPending}>
              {reference ? "Proses (referensi)" : `Proses ${slices.fields.length} bab`}
            </Button>
            {process.isError && <p className="text-sm text-error">{String(process.error)}</p>}
          </form>
        </Card>
      )}

      <ProcessResultModal result={result} onClose={() => setResult(null)} />
    </div>
  );
}

// ── Drag-and-drop upload zone (click-to-browse fallback; reduced-motion safe) ─────
function Dropzone({ onFile, disabled }: { onFile: (f: File) => void; disabled?: boolean }) {
  const [dragging, setDragging] = useState(false);
  const [fileName, setFileName] = useState<string | null>(null);

  const pick = (f: File | undefined | null) => {
    if (!f) return;
    setFileName(f.name);
    onFile(f);
  };

  return (
    <label
      onDragOver={(e) => { e.preventDefault(); if (!disabled) setDragging(true); }}
      onDragLeave={() => setDragging(false)}
      onDrop={(e) => { e.preventDefault(); setDragging(false); if (!disabled) pick(e.dataTransfer.files?.[0]); }}
      className={cn(
        "flex cursor-pointer flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed",
        "px-6 py-10 text-center transition-colors focus-within:outline-2 focus-within:outline-primary",
        dragging ? "border-primary bg-primary/5" : "border-border hover:bg-surface-2",
        disabled && "pointer-events-none opacity-50",
      )}
    >
      <input
        type="file" accept={ACCEPT} className="sr-only" disabled={disabled}
        onChange={(e) => pick(e.target.files?.[0])}
      />
      <span aria-hidden className="text-2xl">📄</span>
      <span className="text-sm font-semibold">
        {fileName ?? "Tarik file ke sini, atau klik untuk pilih"}
      </span>
      <span className="text-xs text-text-muted">PDF, PNG, JPEG, atau WebP</span>
    </label>
  );
}

// ── Staged originals: resume slicing more chapters from a once-uploaded file ─────
function StagedOriginalsCard({
  activeId, onResume,
}: { activeId: string | null; onResume: (u: StagedOriginal) => void }) {
  const [page, setPage] = useState(0);
  const [search, setSearch] = useState("");
  const q = useQuery({
    queryKey: ["admin", "uploads", search, page],
    queryFn: () => adminApi.listUploads({
      q: search || undefined, limit: PAGE_SIZE, offset: page * PAGE_SIZE,
    }),
  });

  const columns: ColumnDef<StagedOriginal>[] = [
    { id: "file", header: "File", cell: ({ row }) => (
      <span className="block max-w-xs truncate font-semibold" title={row.original.file_name}>{row.original.file_name}</span>
    ) },
    { id: "pages", header: "Halaman", cell: ({ row }) => row.original.page_count ?? "—" },
    { id: "slices", header: "Bab dibagi", cell: ({ row }) => <SlicesCell o={row.original} /> },
    { id: "resume", header: "", cell: ({ row }) => (
      <Button size="sm" variant={row.original.upload_id === activeId ? "ghost" : "primary"}
        className="whitespace-nowrap"
        onClick={() => onResume(row.original)}>
        {row.original.upload_id === activeId ? "Sedang dipilih" : "Lanjutkan slice"}
      </Button>
    ) },
  ];

  return (
    <Card padding="lg" elevated className="space-y-3">
      <div>
        <h2 className="font-display text-lg font-bold">File tersimpan · lanjutkan slice</h2>
        <p className="text-sm text-text-muted">
          File diunggah sekali (di GCS). Pilih satu untuk membagi bab lain — <b>tanpa upload ulang</b>.
        </p>
      </div>
      <DataTable
        columns={columns}
        data={q.data?.items ?? []}
        total={q.data?.total ?? 0}
        getRowId={(r) => r.upload_id}
        page={page} pageSize={PAGE_SIZE} onPageChange={setPage}
        search={search} onSearchChange={setSearch}
        isLoading={q.isLoading || q.isFetching}
        searchPlaceholder="Cari file…"
        emptyText="Belum ada file tersimpan."
      />
    </Card>
  );
}

function SlicesCell({ o }: { o: StagedOriginal }) {
  const [open, setOpen] = useState(false);
  if (o.slices.length === 0) return <span className="text-xs text-text-muted">belum ada</span>;

  const visible = o.slices.slice(0, MAX_SLICE_CHIPS);
  const overflow = o.slices.length - visible.length;

  return (
    <>
      <div className="flex max-w-md flex-wrap items-center gap-1.5">
        {visible.map((s) => (
          <SlicePill key={s.source_id} slice={s} />
        ))}
        {overflow > 0 && (
          <button
            type="button"
            onClick={() => setOpen(true)}
            className="inline-flex items-center rounded-full bg-surface-2 px-2 py-0.5 text-xs font-medium text-text-muted hover:bg-surface hover:text-text"
            aria-label={`${overflow} bab lainnya`}
          >
            +{overflow}
          </button>
        )}
      </div>
      <Modal
        open={open}
        onClose={() => setOpen(false)}
        title={`Bab dibagi · ${o.file_name}`}
      >
        <div className="flex flex-wrap gap-1.5">
          {o.slices.map((s) => (
            <SlicePill key={s.source_id} slice={s} />
          ))}
        </div>
      </Modal>
    </>
  );
}

function SlicePill({ slice: initial }: { slice: StagedSlice }) {
  const busy = !INGEST_DONE.has(initial.status);
  const q = useQuery({
    queryKey: ["admin", "source", initial.source_id],
    queryFn: () => adminApi.getSource(initial.source_id),
    enabled: busy,
    staleTime: busy ? 10_000 : Infinity,
    refetchOnWindowFocus: busy,
  });
  const status = q.data?.status ?? initial.status;
  const failed = status === "failed";
  const ready = status === "ready";

  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs",
        failed ? "bg-error/10 text-error" : ready ? "bg-success/10 text-success" : "bg-primary/10 text-primary",
      )}
    >
      <span className="inline-flex items-center gap-1">
        {initial.chapter_no != null ? `Bab ${initial.chapter_no}` : "ref"}
        {initial.page_start != null ? ` · p.${initial.page_start}–${initial.page_end}` : ""}
        {ready ? " ✓" : failed ? " ✗" : (
          <span className="inline-flex items-center gap-0.5">
            <span className="size-1 animate-pulse rounded-full bg-primary" />
            {status === "parsing" ? " parse" : ""}
          </span>
        )}
      </span>
      {failed && <ReingestButton sourceId={initial.source_id} compact />}
    </span>
  );
}

// ── Post-process "what's next" modal (live ingestion status + Generate CTA) ──────
function ProcessResultModal({ result, onClose }: { result: ProcessOut | null; onClose: () => void }) {
  const navigate = useNavigate();
  const items = result?.items ?? [];
  const chapterCount = items.filter((it) => it.chapter_id != null).length;
  const title = chapterCount > 0
    ? `✓ ${chapterCount} bab diproses`
    : "✓ Referensi diproses";

  return (
    <Modal open={!!result} onClose={onClose} title={title}>
      <div className="space-y-4">
        <p className="text-sm text-text-muted">
          Ekstraksi materi berjalan di <b>latar belakang</b>. Begitu status <b>Siap</b>, buka babnya
          untuk <b>generate bank soal</b>.
        </p>

        <div className="space-y-2">
          {items.map((it) => (
            <ResultRow key={it.source_id} item={it} onOpen={() => {
              if (it.chapter_id) { onClose(); navigate(`/admin/chapters/${it.chapter_id}`); }
            }} />
          ))}
        </div>

        <div className="flex justify-end gap-2 border-t border-border pt-3">
          <Button variant="ghost" onClick={onClose}>Tutup</Button>
          {chapterCount > 0 && (
            <Button onClick={() => { onClose(); navigate("/admin/chapters"); }}>
              Lihat semua bab →
            </Button>
          )}
        </div>
      </div>
    </Modal>
  );
}

function ResultRow({ item, onOpen }: { item: ProcessResultItem; onOpen: () => void }) {
  const isDuplicate = item.status === "duplicate";
  const q = useQuery({
    queryKey: ["admin", "source", item.source_id],
    queryFn: () => adminApi.getSource(item.source_id),
    enabled: !isDuplicate,
    staleTime: 10_000,
    refetchOnWindowFocus: (query) =>
      !INGEST_DONE.has((query.state.data as { status?: string } | undefined)?.status ?? "pending"),
  });
  const status = isDuplicate ? "duplicate" : (q.data?.status ?? "pending");
  const chunks = q.data?.chunk_count ?? 0;

  return (
    <div className="flex items-center justify-between gap-3 rounded-lg bg-surface-2 px-3 py-2.5">
      <div className="min-w-0">
        <p className="font-semibold">{item.chapter_no != null ? `Bab ${item.chapter_no}` : "Referensi"}</p>
        <p className="truncate text-xs text-text-muted">{item.source_id.slice(0, 8)}</p>
      </div>
      <div className="flex flex-wrap items-center justify-end gap-2">
        <IngestBadge status={status} chunks={chunks} />
        {status === "failed" && <ReingestButton sourceId={item.source_id} />}
        {item.chapter_id && (
          <Button size="sm" variant={status === "ready" ? "primary" : "ghost"} onClick={onOpen}>
            {status === "ready" ? "Buka & Generate →" : "Buka bab"}
          </Button>
        )}
      </div>
    </div>
  );
}

function ReingestButton({ sourceId, compact }: { sourceId: string; compact?: boolean }) {
  const qc = useQueryClient();
  const reingest = useMutation({
    mutationFn: () => adminApi.reingestSource(sourceId),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["admin", "uploads"] });
      void qc.invalidateQueries({ queryKey: ["admin", "source", sourceId] });
    },
  });
  return (
    <Button
      type="button"
      size="sm"
      variant="ghost"
      className={compact ? "h-6 min-h-0 px-1.5 text-[10px]" : undefined}
      loading={reingest.isPending}
      title="Jalankan ulang ekstraksi (tanpa upload/slice ulang)"
      onClick={(e) => { e.stopPropagation(); reingest.mutate(); }}
    >
      ↻ {compact ? "" : "Coba lagi"}
    </Button>
  );
}

function IngestBadge({ status, chunks }: { status: string; chunks: number }) {
  if (status === "ready")
    return <span className="rounded-full bg-success/15 px-2 py-0.5 text-xs font-semibold text-success">✓ Siap · {chunks} chunk</span>;
  if (status === "failed")
    return <span className="rounded-full bg-error/15 px-2 py-0.5 text-xs font-semibold text-error">✗ Gagal</span>;
  if (status === "duplicate")
    return <span className="rounded-full bg-surface px-2 py-0.5 text-xs font-semibold text-text-muted">Sudah ada</span>;
  return (
    <span className="flex items-center gap-1.5 rounded-full bg-primary/10 px-2 py-0.5 text-xs font-semibold text-primary">
      <span className="size-1.5 animate-pulse rounded-full bg-primary" />
      Memproses…
    </span>
  );
}

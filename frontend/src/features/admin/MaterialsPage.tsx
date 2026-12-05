import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";

import { adminApi } from "@/entities/admin/api";
import type { SignedUrl, SourceAdmin } from "@/entities/admin/types";
import { Button } from "@/shared/ui/Button";
import { cn } from "@/shared/lib/cn";
import { Card } from "@/shared/ui/Card";
import { DataTable } from "@/shared/ui/DataTable";
import { Input, onlyDigits } from "@/shared/ui/Input";
import { Modal } from "@/shared/ui/Modal";

const PAGE_SIZE = 10;

const FILE_TYPES = [
  { value: "pdf", label: "PDF" },
  { value: "image", label: "Gambar" },
  { value: "all", label: "Semua" },
] as const;

export function MaterialsPage() {
  return (
    <div className="space-y-6">
      <h1 className="font-display text-2xl font-extrabold">Sumber</h1>
      <SourcesTable />
    </div>
  );
}

// ── Sources DataTable ──────────────────────────────────────────────────────────
function SourcesTable() {
  const [page, setPage] = useState(0);
  const [search, setSearch] = useState("");
  const [fileType, setFileType] = useState<string>("pdf");
  const q = useQuery({
    queryKey: ["admin", "sources", search, fileType, page],
    queryFn: () => adminApi.listSources({
      q: search || undefined, file_type: fileType, limit: PAGE_SIZE, offset: page * PAGE_SIZE,
    }),
  });

  const columns: ColumnDef<SourceAdmin>[] = [
    { id: "file", header: "File", accessorKey: "file_name",
      cell: ({ row }) => <span className="block max-w-xs truncate" title={row.original.file_name}>{row.original.file_name}</span> },
    { id: "lesson", header: "Bab (lesson)", cell: ({ row }) => (
      <PayloadCell key={`${row.original.id}-lesson`} s={row.original} field="lesson" />
    ) },
    { id: "jlpt", header: "JLPT", cell: ({ row }) => (
      <PayloadCell key={`${row.original.id}-jlpt`} s={row.original} field="jlpt" />
    ) },
    { id: "status", header: "Status", accessorKey: "status",
      cell: ({ row }) => <StatusBadge status={row.original.status} /> },
    { id: "chunks", header: "Chunks", accessorKey: "chunk_count" },
    { id: "view", header: "Lihat", cell: ({ row }) => <ViewCell s={row.original} /> },
  ];

  return (
    <Card padding="lg" elevated className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-display text-lg font-bold">Sumber</h2>
          <p className="text-sm text-text-muted">Set <b>Bab</b>/<b>JLPT</b> tiap sumber (memperbarui Qdrant + DB).</p>
        </div>
        <label className="flex items-center gap-2 text-sm text-text-muted">
          Tipe file
          <select
            value={fileType}
            onChange={(e) => { setFileType(e.target.value); setPage(0); }}
            className="h-9 rounded-lg border border-border bg-surface px-2 text-sm text-text"
          >
            {FILE_TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
          </select>
        </label>
      </div>
      <DataTable
        columns={columns}
        data={q.data?.items ?? []}
        total={q.data?.total ?? 0}
        getRowId={(r) => r.id}
        page={page} pageSize={PAGE_SIZE} onPageChange={setPage}
        search={search} onSearchChange={setSearch}
        isLoading={q.isLoading || q.isFetching}
        searchPlaceholder="Cari file…"
        emptyText="Belum ada sumber."
      />
    </Card>
  );
}

function StatusBadge({ status }: { status: string }) {
  const tone = status === "ready" ? "bg-success/15 text-success"
    : status === "failed" ? "bg-error/15 text-error" : "bg-surface-2 text-text-muted";
  return <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${tone}`}>{status}</span>;
}

function PayloadCell({ s, field }: { s: SourceAdmin; field: "lesson" | "jlpt" }) {
  const qc = useQueryClient();
  const serverVal =
    field === "lesson"
      ? (s.lesson != null ? String(s.lesson) : "")
      : (s.jlpt ?? "");
  // Draft only while editing — otherwise always mirror the server row (avoids stale local state
  // when React reuses the cell across pagination/refetch).
  const [draft, setDraft] = useState<string | null>(null);
  const val = draft ?? serverVal;
  const save = useMutation({
    mutationFn: () =>
      adminApi.setSourcePayload(
        s.id,
        field === "lesson" ? { lesson: Number(val) } : { jlpt: val },
      ),
    onSuccess: () => {
      setDraft(null);
      void qc.invalidateQueries({ queryKey: ["admin", "sources"] });
      void qc.invalidateQueries({ queryKey: ["admin", "source", s.id] });
      void qc.invalidateQueries({ queryKey: ["admin", "chapters"] });
    },
  });
  const dirty =
    field === "lesson"
      ? val !== "" && Number(val) !== s.lesson
      : val !== (s.jlpt ?? "");
  return (
    <div className="inline-flex items-center gap-1">
      <Input
        className={cn(
          // inputClass includes w-full — override so the cell stays narrow
          "h-8 !min-w-0 shrink-0 px-1.5 text-center text-sm tabular-nums h-[40px]",
          field === "lesson" ? "!w-[40px]" : "!w-12",
        )}
        inputMode={field === "lesson" ? "numeric" : undefined}
        onInput={field === "lesson" ? onlyDigits : undefined}
        value={val}
        onChange={(e) => setDraft(e.target.value)}
        placeholder={field === "lesson" ? "—" : "N5"}
        aria-label={field === "lesson" ? `Bab untuk ${s.file_name}` : `JLPT untuk ${s.file_name}`}
      />
      {dirty && (
        <Button
          size="sm" variant="ghost" className="shrink-0 px-2"
          loading={save.isPending} onClick={() => save.mutate()}
        >
          Set
        </Button>
      )}
      {save.isSuccess && <span className="shrink-0 text-xs text-success">✓</span>}
    </div>
  );
}

function ViewCell({ s }: { s: SourceAdmin }) {
  const [open, setOpen] = useState(false);
  const signed = useQuery<SignedUrl>({
    queryKey: ["admin", "signed", s.id], queryFn: () => adminApi.sourceSignedUrl(s.id), enabled: open,
  });
  if (!s.has_file) return <span className="text-xs text-text-muted">—</span>;
  return (
    <>
      <Button size="sm" variant="ghost" onClick={() => setOpen(true)}>👁 Lihat</Button>
      <Modal open={open} onClose={() => setOpen(false)} title={s.file_name}>
        {signed.isLoading && <p className="text-sm text-text-muted">Memuat…</p>}
        {signed.isError && <p className="text-sm text-error">Gagal memuat file.</p>}
        {signed.data && (
          signed.data.is_image ? (
            <img src={signed.data.url} alt={s.file_name} className="mx-auto max-h-[70vh] rounded-lg" />
          ) : (
            <a href={signed.data.url} target="_blank" rel="noreferrer" className="text-primary underline">
              Buka file ({s.mime_type ?? "file"}) ↗
            </a>
          )
        )}
      </Modal>
    </>
  );
}

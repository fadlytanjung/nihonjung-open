import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";

import { adminApi, type GenerateParams } from "@/entities/admin/api";
import {
  EXERCISE_TYPES,
  TYPE_LABEL,
  type ChapterAdmin,
  type ExerciseAdmin,
} from "@/entities/admin/types";
import { cn } from "@/shared/lib/cn";
import { Button } from "@/shared/ui/Button";
import { Card } from "@/shared/ui/Card";
import { DataTable } from "@/shared/ui/DataTable";
import { Input, onlyDigits } from "@/shared/ui/Input";
import { Modal } from "@/shared/ui/Modal";
import { Spinner } from "@/shared/ui/Spinner";

import { ExerciseReviewPanel } from "./ExerciseReviewPanel";

type Tab = "generate" | "exercises" | "material" | "runs";
const TABS: { key: Tab; label: string }[] = [
  { key: "generate", label: "⚡ Generate" },
  { key: "exercises", label: "📝 Soal" },
  { key: "material", label: "📖 Material" },
  { key: "runs", label: "🕘 Riwayat" },
];
const PAGE_SIZE = 10;
const EX_STATUS_FILTERS = [
  { value: "active", label: "Aktif" },
  { value: "archived", label: "Arsip" },
  { value: "flagged", label: "Ditandai" },
] as const;
type ExStatusFilter = (typeof EX_STATUS_FILTERS)[number]["value"];

export function ChapterDetail({ chapter, onBack }: { chapter: ChapterAdmin; onBack: () => void }) {
  const [tab, setTab] = useState<Tab>("generate");
  const material = useQuery({
    queryKey: ["admin", "material", chapter.id], queryFn: () => adminApi.chapterMaterial(chapter.id),
  });

  return (
    <div className="space-y-5">
      <div>
        <button type="button" onClick={onBack} className="text-sm text-primary hover:underline">← Semua chapter</button>
        <div className="mt-1 flex flex-wrap items-center gap-3">
          <h1 className="font-display text-2xl font-extrabold">
            Bab {chapter.chapter_no}{chapter.title_id ? ` · ${chapter.title_id}` : ""}
          </h1>
          <StatusPill status={chapter.status} />
        </div>
        <p className="text-sm text-text-muted">
          {chapter.level} · {chapter.exercise_count} soal ·{" "}
          {material.data ? `${material.data.chunk_count} chunk material` : "memuat material…"}
        </p>
        <PublishControls chapter={chapter} />
      </div>

      <div className="flex gap-1 border-b border-border">
        {TABS.map((t) => (
          <button key={t.key} type="button" onClick={() => setTab(t.key)}
            className={cn(
              "border-b-2 px-4 py-2 text-sm font-medium transition-colors",
              tab === t.key ? "border-primary text-primary" : "border-transparent text-text-muted hover:text-text",
            )}>
            {t.label}
          </button>
        ))}
      </div>

      {tab === "generate" && <GenerateTab chapter={chapter} materialChunks={material.data?.chunk_count} />}
      {tab === "exercises" && <ExercisesTab chapterId={chapter.id} />}
      {tab === "material" && <MaterialTab chapterId={chapter.id} />}
      {tab === "runs" && <RunsTab chapterId={chapter.id} />}
    </div>
  );
}

// ── Publish / status ───────────────────────────────────────────────────────────
export function StatusPill({ status }: { status: string }) {
  const published = status === "published";
  return (
    <span className={cn(
      "rounded-full px-2.5 py-0.5 text-xs font-semibold",
      published ? "bg-success/15 text-success" : "bg-surface-2 text-text-muted",
    )}>
      {published ? "Terbit" : "Draft"}
    </span>
  );
}

function PublishControls({ chapter }: { chapter: ChapterAdmin }) {
  const qc = useQueryClient();
  const published = chapter.status === "published";
  const canPublish = chapter.exercise_count > 0;
  const invalidate = () => {
    void qc.invalidateQueries({ queryKey: ["admin", "chapter", chapter.id] });
    void qc.invalidateQueries({ queryKey: ["admin", "chapters"] });
  };
  const publish = useMutation({ mutationFn: () => adminApi.publishChapter(chapter.id), onSuccess: invalidate });
  const unpublish = useMutation({ mutationFn: () => adminApi.unpublishChapter(chapter.id), onSuccess: invalidate });

  return (
    <div className="mt-3 flex flex-wrap items-center gap-2">
      {published ? (
        <Button size="sm" variant="ghost" loading={unpublish.isPending} onClick={() => unpublish.mutate()}>
          Tarik ke draft
        </Button>
      ) : (
        <span title={canPublish ? undefined : "Tambah soal dulu"}>
          <Button size="sm" variant="success" loading={publish.isPending} disabled={!canPublish}
            onClick={() => publish.mutate()}>
            Publish
          </Button>
        </span>
      )}
      {!published && !canPublish && (
        <span className="text-xs text-text-muted">Tambah soal dulu sebelum publish.</span>
      )}
      {(publish.isError || unpublish.isError) && (
        <span className="text-xs text-error">{String(publish.error ?? unpublish.error)}</span>
      )}
    </div>
  );
}

// ── Generate ─────────────────────────────────────────────────────────────────
function GenerateTab({ chapter, materialChunks }: { chapter: ChapterAdmin; materialChunks?: number }) {
  const qc = useQueryClient();
  // default to a JLPT/Duolingo-weighted spread (~15) so one-click Generate emphasizes production
  // (fill/build/match/translate/speak) over passive mcq; the LLM still skips unsupported types.
  const [counts, setCounts] = useState<Record<string, number>>({
    fill_blank: 4, build_sentence: 4, match_pairs: 3, translate_word: 2, speak_repeat: 2,
  });
  const [withEn, setWithEn] = useState(false);
  const [mode, setMode] = useState<"topup" | "rebuild">("topup");
  const [showSuccess, setShowSuccess] = useState(false);
  const total = Object.values(counts).reduce((a, b) => a + (b || 0), 0);

  const generate = useMutation({
    mutationFn: () => {
      const counts_by_type = Object.fromEntries(Object.entries(counts).filter(([, n]) => n > 0));
      const params: GenerateParams = { counts_by_type, langs: withEn ? ["id", "en"] : ["id"], mode, level: chapter.level };
      return adminApi.generate(chapter.id, params);
    },
    onSuccess: (data) => {
      void qc.invalidateQueries({ queryKey: ["admin", "ex", chapter.id] });
      void qc.invalidateQueries({ queryKey: ["admin", "runs", chapter.id] });
      void qc.invalidateQueries({ queryKey: ["admin", "chapters"] });
      void qc.invalidateQueries({ queryKey: ["admin", "chapter", chapter.id] });
      if (data.status === "done") setShowSuccess(true);
    },
  });

  const resetGenerate = () => {
    generate.reset();
    setShowSuccess(false);
  };

  return (
    <div className="space-y-4">
      {materialChunks === 0 && (
        <Card padding="md" className="border-error/40 bg-error/5 text-sm">
          ⚠ <b>Belum ada material</b> untuk Bab {chapter.chapter_no}. Generate akan kosong — set <i>lesson</i>{" "}
          sumber di menu <b>Materi</b>, atau cek tab <b>Material</b>.
        </Card>
      )}
      <Card padding="lg" elevated className="space-y-4">
        <div>
          <h2 className="font-display text-lg font-bold">Generate — satu klik, seluruh bank</h2>
          <p className="text-sm text-text-muted">LLM membuat soal yang di-grounding ke material bab ini.</p>
        </div>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
          {EXERCISE_TYPES.map((t) => (
            <label key={t} className="rounded-xl border border-border p-3">
              <span className="block text-sm font-semibold">{TYPE_LABEL[t]}</span>
              <span className="block text-xs text-text-muted">{t}</span>
              <Input
                className="mt-2" inputMode="numeric" onInput={onlyDigits}
                value={String(counts[t] ?? 0)}
                onChange={(e) => setCounts({ ...counts, [t]: Number(e.target.value.replace(/[^0-9]/g, "")) || 0 })}
              />
            </label>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-5 text-sm">
          <span className="font-semibold">Total: {total} soal</span>
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={withEn} onChange={(e) => setWithEn(e.target.checked)} className="size-4" />
            Juga EN <span className="text-text-muted">(default: ID saja)</span>
          </label>
          <label className="flex items-center gap-2">
            Mode
            <select value={mode} onChange={(e) => setMode(e.target.value as "topup" | "rebuild")}
              className="h-10 rounded-lg border border-border bg-surface px-3">
              <option value="topup">Top-up (anti-duplikat)</option>
              <option value="rebuild">Rebuild (ganti lama)</option>
            </select>
          </label>
        </div>
        {showSuccess && generate.data && (
          <RunResult
            totals={generate.data.totals}
            status={generate.data.status}
            error={generate.data.error}
            success
          />
        )}
        <div className="flex flex-wrap items-center gap-3">
          <Button
            size="lg"
            onClick={() => generate.mutate()}
            loading={generate.isPending}
            disabled={total === 0 || showSuccess}
          >
            {generate.isPending ? "Menghasilkan via LLM… (~10–30 dtk)" : `Generate ${total} soal`}
          </Button>
          {showSuccess && (
            <Button size="lg" variant="ghost" onClick={resetGenerate}>
              Reset
            </Button>
          )}
        </div>
        {generate.isError && <p className="text-sm text-error">{String(generate.error)}</p>}
        {generate.data && generate.data.status === "failed" && !showSuccess && (
          <RunResult totals={generate.data.totals} status={generate.data.status} error={generate.data.error} />
        )}
      </Card>
    </div>
  );
}

function RunResult({ totals, status, error, success }: {
  totals: Record<string, unknown> | null; status: string; error: string | null; success?: boolean;
}) {
  const t = totals ?? {};
  const n = (k: string) => Number(t[k] ?? 0);
  const created = n("created");
  return (
    <Card
      padding="md"
      className={cn(
        "text-sm",
        success || created > 0 ? "border-success/40 bg-success/5" : "border-border bg-surface-2",
      )}
    >
      <p className="font-semibold">
        {success && created > 0
          ? `✓ Berhasil — ${created} soal ditambahkan ke bank`
          : created > 0
            ? `✓ ${created} soal dibuat`
            : "Tidak ada soal baru"}
        {" · "}
        <span className="text-text-muted">{String(t.batch_action ?? status)}</span>
      </p>
      {success && created > 0 && (
        <p className="mt-1 text-xs text-text-muted">
          Cek tab <b>Soal</b> atau publish bab. Klik <b>Reset</b> untuk mengatur batch baru.
        </p>
      )}
      <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-xs text-text-muted">
        <span>LLM: {n("generated")}</span><span>duplikat: {n("skipped_duplicate")}</span>
        <span>invalid: {n("dropped_invalid")}</span><span>arsip: {n("archived")}</span>
        <span>token: {n("input_tokens")}/{n("output_tokens")}</span>
      </div>
      {error && <p className="mt-1 text-error">{error}</p>}
      {n("generated") === 0 && !error && <p className="mt-2 text-error">⚠ LLM kosong — material bab kemungkinan kosong.</p>}
    </Card>
  );
}

// ── Exercises (server-paginated DataTable + detail modal) ──────────────────────
function ExercisesTab({ chapterId }: { chapterId: string }) {
  const [page, setPage] = useState(0);
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<ExStatusFilter>("active");
  const [detail, setDetail] = useState<ExerciseAdmin | null>(null);
  const q = useQuery({
    queryKey: ["admin", "ex", chapterId, status, search, page],
    queryFn: () => adminApi.listExercises(chapterId, {
      status, q: search || undefined, limit: PAGE_SIZE, offset: page * PAGE_SIZE,
    }),
  });

  const columns: ColumnDef<ExerciseAdmin>[] = [
    { id: "type", header: "Jenis", cell: ({ row }) => (
      <span className="rounded bg-primary/10 px-1.5 py-0.5 text-xs font-semibold text-primary">{TYPE_LABEL[row.original.type] ?? row.original.type}</span>
    ) },
    { id: "stem", header: "Soal", cell: ({ row }) => <span className="block max-w-md truncate">{stem(row.original)}</span> },
    { id: "difficulty", header: "Lvl", accessorKey: "difficulty" },
    { id: "version", header: "Ver", cell: ({ row }) => <>v{row.original.version}{row.original.edited && <span className="text-success"> ·e</span>}</> },
    ...(status !== "active"
      ? [{
          id: "status",
          header: "Status",
          cell: ({ row }: { row: { original: ExerciseAdmin } }) => (
            <span className="text-xs text-text-muted">{row.original.status}</span>
          ),
        } satisfies ColumnDef<ExerciseAdmin>]
      : []),
    { id: "detail", header: "", cell: ({ row }) => <Button size="sm" variant="ghost" onClick={() => setDetail(row.original)}>Detail</Button> },
  ];

  const emptyText = status === "active"
    ? "Belum ada soal aktif. Buka tab Generate."
    : status === "archived"
      ? "Tidak ada soal arsip untuk bab ini."
      : "Tidak ada soal ditandai untuk bab ini.";

  return (
    <>
      <div className="flex flex-wrap gap-1">
        {EX_STATUS_FILTERS.map((f) => (
          <button
            key={f.value}
            type="button"
            onClick={() => { setStatus(f.value); setPage(0); }}
            className={cn(
              "rounded-lg px-3 py-1.5 text-sm font-medium transition-colors",
              status === f.value
                ? "bg-primary text-cream"
                : "bg-surface-2 text-text-muted hover:text-text",
            )}
          >
            {f.label}
          </button>
        ))}
      </div>
      <DataTable
        columns={columns} data={q.data?.items ?? []} total={q.data?.total ?? 0}
        page={page} pageSize={PAGE_SIZE} onPageChange={setPage}
        search={search} onSearchChange={setSearch} isLoading={q.isLoading || q.isFetching}
        searchPlaceholder="Cari soal…" emptyText={emptyText}
      />
      <Modal open={!!detail} onClose={() => setDetail(null)} title={detail ? (TYPE_LABEL[detail.type] ?? detail.type) : ""}>
        {detail && (
          <ExerciseReviewPanel
            ex={detail}
            allowRepeatImprove
            onChanged={() => q.refetch()}
          />
        )}
      </Modal>
    </>
  );
}

// ── Material ─────────────────────────────────────────────────────────────────
function MaterialTab({ chapterId }: { chapterId: string }) {
  const [showPreview, setShowPreview] = useState(false);
  const q = useQuery({ queryKey: ["admin", "material", chapterId], queryFn: () => adminApi.chapterMaterial(chapterId) });
  if (q.isLoading) return <Loading />;
  const m = q.data;
  if (!m) return <p className="text-sm text-error">Gagal memuat material.</p>;
  return (
    <div className="space-y-3">
      <Card padding="md">
        <p className="text-sm"><b>{m.chunk_count}</b> chunk dari <b>{m.sources.length}</b> sumber (lesson = {m.chapter_no}).</p>
        {m.chunk_count === 0 && (
          <p className="mt-2 text-sm text-error">⚠ Tidak ada material. Set <i>lesson</i> = {m.chapter_no} pada sumber di menu <b>Materi</b>.</p>
        )}
        {m.sources.length > 0 && (
          <table className="mt-2 w-full text-sm">
            <thead className="text-left text-xs text-text-muted"><tr><th>Sumber</th><th>Lesson</th><th>Chunks</th></tr></thead>
            <tbody>{m.sources.map((s) => (
              <tr key={s.source_id} className="border-t border-border"><td className="py-1">{s.file_name}</td><td>{s.lesson ?? "—"}</td><td>{s.chunk_count}</td></tr>
            ))}</tbody>
          </table>
        )}
      </Card>
      {m.markdown_preview && (
        <Card padding="md">
          <button type="button" onClick={() => setShowPreview((p) => !p)} className="text-sm font-semibold">
            {showPreview ? "▾" : "▸"} Preview material (yang dibaca LLM)
          </button>
          {showPreview && (
            <pre className="mt-2 max-h-96 overflow-auto whitespace-pre-wrap rounded bg-surface-2 p-3 text-xs">{m.markdown_preview}</pre>
          )}
        </Card>
      )}
    </div>
  );
}

// ── Runs ───────────────────────────────────────────────────────────────────────
function RunsTab({ chapterId }: { chapterId: string }) {
  const runs = useQuery({ queryKey: ["admin", "runs", chapterId], queryFn: () => adminApi.listRuns(chapterId) });
  if (runs.isLoading) return <Loading />;
  if (!runs.data?.length) return <p className="py-8 text-center text-sm text-text-muted">Belum ada generation run.</p>;
  return (
    <div className="overflow-x-auto rounded-xl border border-border bg-surface">
      <table className="w-full text-sm">
        <thead className="bg-surface-2 text-left text-xs uppercase text-text-muted"><tr><th className="px-3 py-2">Waktu</th><th className="px-3 py-2">Status</th><th className="px-3 py-2">Totals</th></tr></thead>
        <tbody>{runs.data.map((r) => (
          <tr key={r.id} className="border-t border-border">
            <td className="px-3 py-2 align-top">{r.created_at?.slice(0, 19).replace("T", " ")}</td>
            <td className="px-3 py-2 align-top">{r.status}</td>
            <td className="px-3 py-2 align-top text-xs text-text-muted">
              {r.totals
                ? <pre className="max-h-40 overflow-y-auto whitespace-pre-wrap rounded bg-surface-2 p-2 text-xs">{JSON.stringify(r.totals, null, 2)}</pre>
                : (r.error ?? "")}
            </td>
          </tr>
        ))}</tbody>
      </table>
    </div>
  );
}

// ── shared bits ──────────────────────────────────────────────────────────────
function Loading() { return <div className="flex justify-center py-10"><Spinner /></div>; }

function stem(ex: ExerciseAdmin): string {
  const c = ex.content;
  return (
    (c.stem_id as string) || (c.prompt_id as string) || (c.sentence_id as string) ||
    (c.ja as string) || (c.base as string) || "(item)"
  );
}

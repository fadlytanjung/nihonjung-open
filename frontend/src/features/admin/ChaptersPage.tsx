import { useState } from "react";
import { useForm } from "react-hook-form";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import type { ColumnDef } from "@tanstack/react-table";

import { adminApi } from "@/entities/admin/api";
import type { ChapterAdmin } from "@/entities/admin/types";
import { Button } from "@/shared/ui/Button";
import { Card } from "@/shared/ui/Card";
import { DataTable } from "@/shared/ui/DataTable";
import { Field, Input, onlyDigits, toNumber } from "@/shared/ui/Input";
import { StatusPill } from "./ChapterDetail";

const PAGE_SIZE = 10;
const CHAPTERS_KEY = ["admin", "chapters"] as const;

interface RegisterForm {
  level: string;
  chapter_no?: number;
  title_id?: string;
}

export function ChaptersPage() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const chapters = useQuery({ queryKey: CHAPTERS_KEY, queryFn: adminApi.listChapters });
  const [page, setPage] = useState(0);
  const [search, setSearch] = useState("");

  const form = useForm<RegisterForm>({ defaultValues: { level: "N5", chapter_no: 1 } });
  const register = useMutation({
    mutationFn: (v: RegisterForm) => adminApi.registerChapter({
      level: v.level, chapter_no: v.chapter_no!, title_id: v.title_id || null,
    }),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: CHAPTERS_KEY }); form.reset({ level: "N5" }); },
  });

  const all = chapters.data ?? [];
  const filtered = search
    ? all.filter((c) => `bab ${c.chapter_no} ${c.title_id ?? ""} ${c.level}`.toLowerCase().includes(search.toLowerCase()))
    : all;
  const slice = filtered.slice(page * PAGE_SIZE, page * PAGE_SIZE + PAGE_SIZE);

  const autofill = useMutation({
    mutationFn: (id: string) => adminApi.autofillChapterTitleEn(id),
    onSuccess: () => void qc.invalidateQueries({ queryKey: CHAPTERS_KEY }),
  });

  const columns: ColumnDef<ChapterAdmin>[] = [
    { id: "bab", header: "Bab", cell: ({ row }) => <span className="font-semibold">Bab {row.original.chapter_no}</span> },
    { header: "Judul (ID)", accessorKey: "title_id", cell: ({ row }) => row.original.title_id ?? "—" },
    { id: "title_en", header: "Judul (EN)", cell: ({ row }) => (
      row.original.title_en ? (
        <span>{row.original.title_en}</span>
      ) : row.original.title_id ? (
        <Button
          size="sm" variant="ghost" loading={autofill.isPending}
          onClick={() => autofill.mutate(row.original.id)}
        >
          Terjemah →
        </Button>
      ) : (
        <span className="text-text-muted">—</span>
      )
    ) },
    { header: "Level", accessorKey: "level" },
    { id: "status", header: "Status", cell: ({ row }) => <StatusPill status={row.original.status} /> },
    { id: "material", header: "Materi", cell: ({ row }) => <MaterialBadge count={row.original.material_source_count} /> },
    { header: "Soal", accessorKey: "exercise_count" },
    { id: "open", header: "", cell: ({ row }) => (
      <Button size="sm" onClick={() => navigate(`/admin/chapters/${row.original.id}`)}>Buka →</Button>
    ) },
  ];

  return (
    <div className="space-y-6">
      <h1 className="font-display text-2xl font-extrabold">Chapters</h1>

      <Card padding="lg" elevated>
        <h2 className="mb-3 font-display text-lg font-bold">Register chapter</h2>
        <form onSubmit={form.handleSubmit((v) => register.mutate(v))} className="flex flex-wrap items-end gap-3">
          <div className="w-24"><Field label="Level"><Input {...form.register("level", { required: true })} /></Field></div>
          <div className="w-24">
            <Field label="Bab" error={form.formState.errors.chapter_no && "wajib"}>
              <Input inputMode="numeric" onInput={onlyDigits}
                {...form.register("chapter_no", { required: true, setValueAs: toNumber })} />
            </Field>
          </div>
          <div className="w-64"><Field label="Judul (ID)"><Input {...form.register("title_id")} /></Field></div>
          <Button type="submit" loading={register.isPending}>Simpan</Button>
        </form>
      </Card>

      <DataTable
        columns={columns}
        data={slice}
        total={filtered.length}
        page={page} pageSize={PAGE_SIZE} onPageChange={setPage}
        search={search} onSearchChange={setSearch}
        isLoading={chapters.isLoading}
        searchPlaceholder="Cari bab…"
        emptyText="Belum ada chapter. Register di atas, atau slice di menu Unggah & Slice."
      />
    </div>
  );
}

function MaterialBadge({ count }: { count: number }) {
  if (count > 0) {
    return (
      <span className="rounded-full bg-success/15 px-2 py-0.5 text-xs font-semibold text-success">
        ✓ {count} sumber
      </span>
    );
  }
  return (
    <span className="rounded-full bg-surface-2 px-2 py-0.5 text-xs font-semibold text-text-muted">
      belum ada materi
    </span>
  );
}

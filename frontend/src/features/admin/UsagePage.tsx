import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";

import { adminApi } from "@/entities/admin/api";
import type { AdminUsageRow } from "@/entities/admin/types";
import { Card } from "@/shared/ui/Card";
import { DataTable } from "@/shared/ui/DataTable";
import { cn } from "@/shared/lib/cn";

const PAGE_SIZE = 10;

function monthStartIso(): string {
  const d = new Date();
  return new Date(d.getFullYear(), d.getMonth(), 1).toISOString().slice(0, 10);
}

function todayIso(): string {
  const d = new Date();
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
}

function fmtNum(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 1000) return `${(n / 1000).toFixed(1)}k`;
  return String(n);
}

function fmtAudio(seconds: number): string {
  if (seconds >= 3600) return `${(seconds / 3600).toFixed(1)}h`;
  if (seconds >= 60) return `${Math.round(seconds / 60)}m`;
  return `${seconds}s`;
}

function fmtUsd(n: number): string {
  return `$${n.toFixed(n >= 10 ? 2 : 4)}`;
}

export function UsagePage() {
  const [page, setPage] = useState(0);
  const [search, setSearch] = useState("");
  const [from, setFrom] = useState(monthStartIso);
  const [to, setTo] = useState(todayIso);

  const q = useQuery({
    queryKey: ["admin", "usage", from, to, search, page],
    queryFn: () => adminApi.listUsage({
      from,
      to,
      q: search || undefined,
      limit: PAGE_SIZE,
      offset: page * PAGE_SIZE,
    }),
  });

  const data = q.data;
  const spendPct = data
    ? Math.min(100, Math.round((data.totals.est_cost_usd / data.ceiling_usd) * 100))
    : 0;
  const spendTone =
    spendPct >= 90 ? "bg-error"
      : spendPct >= 70 ? "bg-warning"
      : "bg-success";

  const columns = useMemo<ColumnDef<AdminUsageRow>[]>(() => [
    {
      id: "user",
      header: "Pengguna",
      cell: ({ row }) => (
        <div className="min-w-0">
          <p className="truncate font-medium">{row.original.display_name ?? "—"}</p>
          <p className="truncate text-xs text-text-muted">{row.original.email}</p>
        </div>
      ),
    },
    {
      id: "audio",
      header: "Audio",
      accessorKey: "audio_seconds",
      cell: ({ row }) => fmtAudio(row.original.audio_seconds),
    },
    {
      id: "tokens_in",
      header: "Token in",
      accessorKey: "tokens_in",
      cell: ({ row }) => fmtNum(row.original.tokens_in),
    },
    {
      id: "tokens_out",
      header: "Token out",
      accessorKey: "tokens_out",
      cell: ({ row }) => fmtNum(row.original.tokens_out),
    },
    {
      id: "spend",
      header: "Spend",
      accessorKey: "est_cost_usd",
      cell: ({ row }) => (
        <span className="font-semibold tabular-nums">{fmtUsd(row.original.est_cost_usd)}</span>
      ),
    },
  ], []);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-display text-2xl font-extrabold">Pemakaian pengguna</h1>
        <p className="mt-1 text-sm text-text-muted">
          Agregat harian dari <code className="text-xs">usage_daily</code> — audio, token, estimasi biaya.
        </p>
      </div>

      {data && (
        <Card padding="lg" elevated className="space-y-3">
          <div className="flex flex-wrap items-end justify-between gap-3">
            <div>
              <p className="text-xs font-semibold uppercase tracking-wide text-text-muted">
                Total periode
              </p>
              <p className="font-display text-2xl font-extrabold tabular-nums">
                {fmtUsd(data.totals.est_cost_usd)}
                <span className="ml-2 text-base font-semibold text-text-muted">
                  / {fmtUsd(data.ceiling_usd)} cap
                </span>
              </p>
            </div>
            <p className="text-sm text-text-muted">
              {data.from} → {data.to}
            </p>
          </div>
          <div
            className="h-3 overflow-hidden rounded-full bg-surface-2"
            role="progressbar"
            aria-valuenow={spendPct}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-label="Spend vs monthly ceiling"
          >
            <div className={cn("h-full rounded-full transition-[width]", spendTone)} style={{ width: `${spendPct}%` }} />
          </div>
          <div className="flex flex-wrap gap-4 text-sm text-text-muted">
            <span>Audio: <b className="text-text">{fmtAudio(data.totals.audio_seconds)}</b></span>
            <span>Token in: <b className="text-text">{fmtNum(data.totals.tokens_in)}</b></span>
            <span>Token out: <b className="text-text">{fmtNum(data.totals.tokens_out)}</b></span>
            <span>{data.total} pengguna dengan aktivitas</span>
          </div>
        </Card>
      )}

      <Card padding="lg" elevated className="space-y-3">
        <div className="flex flex-wrap items-end gap-3">
          <label className="text-sm">
            <span className="mb-1 block text-xs font-semibold text-text-muted">Dari</span>
            <input
              type="date"
              value={from}
              onChange={(e) => { setFrom(e.target.value); setPage(0); }}
              className="h-9 rounded-lg border border-border bg-surface px-2 text-sm"
            />
          </label>
          <label className="text-sm">
            <span className="mb-1 block text-xs font-semibold text-text-muted">Sampai</span>
            <input
              type="date"
              value={to}
              onChange={(e) => { setTo(e.target.value); setPage(0); }}
              className="h-9 rounded-lg border border-border bg-surface px-2 text-sm"
            />
          </label>
        </div>
        <DataTable
          columns={columns}
          data={data?.items ?? []}
          total={data?.total ?? 0}
          getRowId={(r) => r.user_id}
          page={page}
          pageSize={PAGE_SIZE}
          onPageChange={setPage}
          search={search}
          onSearchChange={setSearch}
          isLoading={q.isLoading || q.isFetching}
          searchPlaceholder="Cari nama atau email…"
          emptyText="Tidak ada pemakaian pada rentang tanggal ini."
        />
      </Card>
    </div>
  );
}

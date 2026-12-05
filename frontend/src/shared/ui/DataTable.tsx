import { useEffect, useMemo, useState } from "react";
import {
  flexRender,
  getCoreRowModel,
  useReactTable,
  type ColumnDef,
} from "@tanstack/react-table";

import { Skeleton } from "@/shared/ui/Skeleton";
import { inputClass } from "@/shared/ui/Input";
import { cn } from "@/shared/lib/cn";

export interface DataTableProps<T> {
  columns: ColumnDef<T>[];
  data: T[];
  total: number;
  page: number;
  pageSize: number;
  onPageChange: (page: number) => void;
  search: string;
  onSearchChange: (s: string) => void;
  isLoading?: boolean;
  searchPlaceholder?: string;
  emptyText?: string;
  /** Stable row identity (defaults to row index). Pass `(r) => r.id` so per-row cell state
   *  (e.g. editable inputs) doesn't go stale across refetches/pagination. */
  getRowId?: (row: T, index: number) => string;
}

/** Server-driven table (react-table): search box (debounced), pagination, loading skeleton. */
export function DataTable<T>({
  columns, data, total, page, pageSize, onPageChange,
  search, onSearchChange, isLoading, searchPlaceholder = "Cari…", emptyText = "Tidak ada data",
  getRowId,
}: DataTableProps<T>) {
  const [term, setTerm] = useState(search);
  useEffect(() => setTerm(search), [search]);
  useEffect(() => {
    const id = setTimeout(() => {
      if (term !== search) { onPageChange(0); onSearchChange(term); }
    }, 350);
    return () => clearTimeout(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [term]);

  // react-table throws if a column has no id, no accessorKey, and a non-/empty-string header.
  // Backfill a stable id by index so a display/action column (e.g. `header: ""`) can't crash.
  const safeColumns = useMemo<ColumnDef<T>[]>(
    () =>
      columns.map((c, i) => {
        const hasId = "id" in c && !!c.id;
        const hasAccessor = "accessorKey" in c && !!(c as { accessorKey?: unknown }).accessorKey;
        const hasStringHeader = typeof c.header === "string" && c.header !== "";
        return hasId || hasAccessor || hasStringHeader ? c : { ...c, id: `col_${i}` };
      }),
    [columns],
  );

  const table = useReactTable({
    data, columns: safeColumns, getCoreRowModel: getCoreRowModel(),
    manualPagination: true, manualFiltering: true, rowCount: total,
    ...(getRowId ? { getRowId } : {}),
  });
  const pageCount = Math.max(1, Math.ceil(total / pageSize));

  return (
    <div className="space-y-3">
      <input
        value={term} onChange={(e) => setTerm(e.target.value)}
        placeholder={searchPlaceholder} className={cn(inputClass, "max-w-xs")}
      />
      <div className="overflow-x-auto rounded-xl border border-border bg-surface">
        <table className="w-full text-sm">
          <thead className="bg-surface-2">
            {table.getHeaderGroups().map((hg) => (
              <tr key={hg.id}>
                {hg.headers.map((h) => (
                  <th key={h.id} className="px-3 py-2.5 text-left text-xs font-semibold uppercase tracking-wide text-text-muted">
                    {h.isPlaceholder ? null : flexRender(h.column.columnDef.header, h.getContext())}
                  </th>
                ))}
              </tr>
            ))}
          </thead>
          <tbody>
            {isLoading ? (
              Array.from({ length: 6 }).map((_, r) => (
                <tr key={r} className="border-t border-border">
                  {columns.map((_c, c) => (
                    <td key={c} className="px-3 py-3"><Skeleton className="h-4 w-full" /></td>
                  ))}
                </tr>
              ))
            ) : data.length === 0 ? (
              <tr>
                <td colSpan={columns.length} className="px-3 py-10 text-center text-text-muted">{emptyText}</td>
              </tr>
            ) : (
              table.getRowModel().rows.map((row) => (
                <tr key={row.id} className="border-t border-border transition-colors hover:bg-surface-2/60">
                  {row.getVisibleCells().map((cell) => (
                    <td key={cell.id} className="px-3 py-2.5 align-middle">
                      {flexRender(cell.column.columnDef.cell, cell.getContext())}
                    </td>
                  ))}
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
      <div className="flex items-center justify-between text-sm text-text-muted">
        <span>{total} total</span>
        <div className="flex items-center gap-2">
          <PagerBtn disabled={page <= 0 || isLoading} onClick={() => onPageChange(page - 1)}>← Prev</PagerBtn>
          <span>Hal. {Math.min(page + 1, pageCount)} / {pageCount}</span>
          <PagerBtn disabled={page >= pageCount - 1 || isLoading} onClick={() => onPageChange(page + 1)}>Next →</PagerBtn>
        </div>
      </div>
    </div>
  );
}

function PagerBtn({ disabled, onClick, children }: { disabled?: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      type="button" disabled={disabled} onClick={onClick}
      className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-surface-2 disabled:opacity-40"
    >{children}</button>
  );
}

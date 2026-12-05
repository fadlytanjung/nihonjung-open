import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { apiFetch } from "@/shared/api/client";

/** `GET /admin/exam-access`, `PATCH /admin/users/:id/exam-access` — backend/docs/10 §8c, spec 005. */
interface Row {
  user_id: string;
  email: string;
  display_name: string | null;
  role: string;
  exam_access: boolean;
}
interface ExamAccess {
  /** false → the database has not run migration 0062; nothing can be saved yet. */
  migrated: boolean;
  items: Row[];
}

const KEY = ["admin", "exam-access"] as const;

/**
 * Who sees exam practice (the JLPT N5 mock exam). It is the only part of the app that names a JLPT
 * level, so it is off for everyone until switched on here. Admins always have it.
 */
export function ExamAccessPage() {
  const qc = useQueryClient();
  const [q, setQ] = useState("");
  const { data, isLoading, error } = useQuery({
    queryKey: [...KEY, q],
    queryFn: () => apiFetch<ExamAccess>(`/admin/exam-access?limit=200${q ? `&q=${encodeURIComponent(q)}` : ""}`),
  });
  const save = useMutation({
    mutationFn: ({ id, on }: { id: string; on: boolean }) =>
      apiFetch<Row>(`/admin/users/${id}/exam-access`, { method: "PATCH", body: JSON.stringify({ exam_access: on }) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: KEY }),
  });

  return (
    <div className="space-y-4">
      <div>
        <h1 className="font-display text-2xl font-extrabold">📝 Akses Ujian</h1>
        <p className="mt-1 text-sm text-text-muted">
          Latihan ujian (simulasi JLPT N5, hasil, dan perkiraan skor) hanya terlihat oleh pengguna yang diaktifkan di
          sini. Admin selalu punya akses.
        </p>
      </div>

      {data && !data.migrated && (
        <div className="space-y-1 rounded-lg border border-warning/40 bg-warning/10 px-3 py-3 text-sm" role="status">
          <p className="font-bold">Database belum dimigrasi.</p>
          <p>
            Jalankan migrasi (menambah kolom <code>quotas.exam_access</code>):{" "}
            <code>cd backend &amp;&amp; make migrate</code>. Sampai itu, pengaturan di bawah belum bisa disimpan.
          </p>
        </div>
      )}
      {save.isError && (
        <p className="rounded-lg border border-error/40 bg-error/10 px-3 py-2 text-sm text-error" role="alert">
          Gagal menyimpan: {String((save.error as Error)?.message ?? save.error)}
        </p>
      )}

      <input
        value={q}
        onChange={(e) => setQ(e.target.value)}
        placeholder="Cari email / nama…"
        aria-label="Cari pengguna"
        className="w-full max-w-sm rounded-lg border border-border bg-surface px-3 py-2 text-sm"
      />

      {isLoading && <p className="text-sm text-text-muted">Memuat…</p>}
      {error && <p className="text-sm text-error">Gagal memuat: {String((error as Error).message)}</p>}

      {data && (
        <div className="overflow-x-auto rounded-xl border border-border bg-surface">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-border text-xs uppercase text-text-muted">
              <tr>
                <th className="px-3 py-2">Pengguna</th>
                <th className="px-3 py-2">Latihan ujian</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((r) => {
                const isAdmin = r.role === "admin";
                const on = isAdmin || r.exam_access;
                return (
                  <tr key={r.user_id} className="border-b border-border last:border-0">
                    <td className="px-3 py-2">
                      <div className="font-medium">{r.display_name ?? "—"}</div>
                      <div className="text-xs text-text-muted">{r.email}</div>
                    </td>
                    <td className="px-3 py-2">
                      {isAdmin ? (
                        <span className="text-text-muted">Aktif (admin)</span>
                      ) : (
                        <label className="inline-flex cursor-pointer items-center gap-2">
                          <input
                            type="checkbox"
                            checked={on}
                            disabled={save.isPending || !data.migrated}
                            onChange={(e) => save.mutate({ id: r.user_id, on: e.target.checked })}
                            aria-label={`Latihan ujian untuk ${r.email}`}
                            className="size-4 accent-[var(--primary)]"
                          />
                          <span>{on ? "Aktif" : "Mati"}</span>
                        </label>
                      )}
                    </td>
                  </tr>
                );
              })}
              {data.items.length === 0 && (
                <tr>
                  <td colSpan={2} className="px-3 py-6 text-center text-text-muted">Tidak ada pengguna.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

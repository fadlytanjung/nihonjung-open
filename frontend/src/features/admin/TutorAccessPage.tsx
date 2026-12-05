import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { apiFetch } from "@/shared/api/client";

/** `GET /admin/tutor-access`, `PATCH /admin/users/:id/tutor-access` — backend/docs/10, spec 004c. */
interface Row {
  user_id: string;
  email: string;
  display_name: string | null;
  tutor_engine: "classic" | "live";
  tutor_session_secs: number | null;
}
interface TutorAccess {
  live_enabled: boolean;
  /** false → the database has not run migration 0061; nothing can be saved yet. */
  migrated: boolean;
  default_session_secs: number;
  items: Row[];
}
interface Patch {
  tutor_engine?: "classic" | "live";
  tutor_session_secs?: number;
  clear_session_secs?: boolean;
}

const KEY = ["admin", "tutor-access"] as const;

/**
 * Who gets the live (open-mic, interruptible) tutor, and for how long a session runs. The live
 * engine costs two to three times more per session, so it is off for everyone until switched on
 * here, user by user.
 */
export function TutorAccessPage() {
  const qc = useQueryClient();
  const [q, setQ] = useState("");
  const { data, isLoading, error } = useQuery({
    queryKey: [...KEY, q],
    queryFn: () => apiFetch<TutorAccess>(`/admin/tutor-access?limit=200${q ? `&q=${encodeURIComponent(q)}` : ""}`),
  });
  const save = useMutation({
    mutationFn: ({ id, patch }: { id: string; patch: Patch }) =>
      apiFetch<Row>(`/admin/users/${id}/tutor-access`, { method: "PATCH", body: JSON.stringify(patch) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: KEY }),
  });

  return (
    <div className="space-y-4">
      <div>
        <h1 className="font-display text-2xl font-extrabold">🎙️ Akses AI Tutor</h1>
        <p className="mt-1 text-sm text-text-muted">
          Mesin <b>live</b> = mik selalu menyala, tutor bisa dipotong (Gemini Live). Biayanya kira-kira 2–3× per
          sesi, jadi hanya aktif untuk pengguna yang dipilih di sini. Lainnya tetap memakai tutor ketuk-untuk-bicara.
        </p>
      </div>

      {data && (!data.migrated || !data.live_enabled) && (
        <div className="space-y-2 rounded-lg border border-warning/40 bg-warning/10 px-3 py-3 text-sm" role="status">
          <p className="font-bold">Tutor live belum aktif di server ini. Yang masih perlu dilakukan:</p>
          <ol className="list-decimal space-y-1 pl-5">
            <li className={data.migrated ? "text-text-muted line-through" : ""}>
              Jalankan migrasi database (menambah 2 kolom di <code>quotas</code>):{" "}
              <code>cd backend &amp;&amp; make migrate</code>
            </li>
            <li className={data.live_enabled ? "text-text-muted line-through" : ""}>
              Nyalakan saklar global: tambahkan <code>TUTOR_LIVE_ENABLED=true</code> ke <code>backend/.env</code>,
              lalu restart API (di produksi: <code>make secret-push</code> + redeploy).
            </li>
            <li>Setelah itu, ubah baris pengguna di bawah menjadi <b>Live</b>.</li>
          </ol>
          {!data.migrated && <p>Sampai migrasi dijalankan, pengaturan di bawah belum bisa disimpan.</p>}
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
                <th className="px-3 py-2">Mesin tutor</th>
                <th className="px-3 py-2">Durasi sesi (detik)</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((r) => (
                <tr key={r.user_id} className="border-b border-border last:border-0">
                  <td className="px-3 py-2">
                    <div className="font-medium">{r.display_name ?? "—"}</div>
                    <div className="text-xs text-text-muted">{r.email}</div>
                  </td>
                  <td className="px-3 py-2">
                    <select
                      value={r.tutor_engine}
                      disabled={save.isPending || !data.migrated}
                      aria-label={`Mesin tutor untuk ${r.email}`}
                      onChange={(e) =>
                        save.mutate({ id: r.user_id, patch: { tutor_engine: e.target.value as Row["tutor_engine"] } })
                      }
                      className="rounded-lg border border-border bg-surface-2 px-2 py-1"
                    >
                      <option value="classic">Klasik (ketuk-untuk-bicara)</option>
                      <option value="live">Live (mik terbuka)</option>
                    </select>
                  </td>
                  <td className="px-3 py-2">
                    <SessionSecs
                      row={r}
                      fallback={data.default_session_secs}
                      disabled={save.isPending || !data.migrated}
                      onSave={(patch) => save.mutate({ id: r.user_id, patch })}
                    />
                  </td>
                </tr>
              ))}
              {data.items.length === 0 && (
                <tr>
                  <td colSpan={3} className="px-3 py-6 text-center text-text-muted">Tidak ada pengguna.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function SessionSecs({
  row,
  fallback,
  disabled,
  onSave,
}: {
  row: Row;
  fallback: number;
  disabled: boolean;
  onSave: (patch: Patch) => void;
}) {
  const [value, setValue] = useState(row.tutor_session_secs?.toString() ?? "");
  const n = Number(value);
  const valid = value === "" || (Number.isInteger(n) && n >= 60 && n <= 540);
  const changed = value !== (row.tutor_session_secs?.toString() ?? "");
  return (
    <div className="flex items-center gap-2">
      <input
        value={value}
        onChange={(e) => setValue(e.target.value.replace(/[^0-9]/g, ""))}
        inputMode="numeric"
        placeholder={`${fallback} (bawaan)`}
        aria-label={`Durasi sesi untuk ${row.email}`}
        aria-invalid={!valid}
        className="w-32 rounded-lg border border-border bg-surface-2 px-2 py-1 aria-[invalid=true]:border-error"
      />
      <button
        type="button"
        disabled={disabled || !valid || !changed}
        onClick={() => onSave(value === "" ? { clear_session_secs: true } : { tutor_session_secs: n })}
        className="rounded-lg bg-primary px-3 py-1 text-sm font-bold text-cream disabled:opacity-40"
      >
        Simpan
      </button>
      {!valid && <span className="text-xs text-error">60–540</span>}
    </div>
  );
}

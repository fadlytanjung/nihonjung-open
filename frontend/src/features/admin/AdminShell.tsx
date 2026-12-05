import { Link, NavLink, Outlet } from "react-router-dom";

import { useNotificationStream } from "@/entities/notifications/useNotificationStream";
import { cn } from "@/shared/lib/cn";

const NAV = [
  { to: "/admin/usage", label: "💲 Pemakaian" },
  { to: "/admin/tutor-access", label: "🎙️ Akses Tutor" },
  { to: "/admin/exam-access", label: "📝 Akses Ujian" },
  { to: "/admin/uploads", label: "📥 Unggah & Slice" },
  { to: "/admin/materials", label: "📂 Sumber" },
  { to: "/admin/chapters", label: "✦ Chapters" },
  { to: "/admin/reports", label: "🏳️ Laporan" },
];

/** Desktop admin layout: header + sidebar nav + routed content (doc 34). */
export function AdminShell() {
  // Same WS as the learner app — admin ingest status uses `admin.source.status_changed`.
  useNotificationStream();

  return (
    <div className="min-h-screen bg-surface-2 text-text">
      <header className="sticky top-0 z-10 flex items-center justify-between border-b border-border bg-surface/95 px-5 py-3 backdrop-blur">
        <span className="font-display text-lg font-extrabold">🏮 NihonJung · Admin</span>
        <Link to="/" className="rounded-lg px-3 py-1.5 text-sm font-medium text-primary hover:bg-surface-2">
          ▣ Buka app belajar
        </Link>
      </header>
      <div className="mx-auto flex max-w-6xl flex-col gap-6 p-5 md:flex-row">
        <nav className="flex gap-1 md:w-52 md:flex-col">
          {NAV.map((n) => (
            <NavLink
              key={n.to} to={n.to}
              className={({ isActive }) => cn(
                "rounded-lg px-3 py-2.5 text-sm font-medium transition-colors",
                isActive ? "bg-primary text-cream shadow-[var(--shadow-card)]" : "text-text hover:bg-surface",
              )}
            >
              {n.label}
            </NavLink>
          ))}
        </nav>
        <main className="min-w-0 flex-1 pb-16">
          <Outlet />
        </main>
      </div>
    </div>
  );
}

import { useQueryClient } from "@tanstack/react-query";

import { meQueryKey } from "@/entities/user/useMe";
import { updateProfile } from "@/lib/authApi";
import { useAuthStore } from "@/store/authStore";

/**
 * Tap-to-switch UI language (ID ↔ EN). Updates `user.ui_lang` in the persisted auth store
 * (instant re-render) AND persists it to the database via PATCH /me, so the choice survives
 * logout/login. 3D flag pill per the design system (raised edge, presses down on tap).
 */
export function LangToggle() {
  const user = useAuthStore((s) => s.user);
  const setUser = useAuthStore((s) => s.setUser);
  const qc = useQueryClient();
  const lang = user?.ui_lang === "id" ? "id" : "en";
  const next = lang === "id" ? "en" : "id";

  const switchLang = () => {
    if (!user) return;
    setUser({ ...user, ui_lang: next }); // optimistic — instant re-render
    void updateProfile({ ui_lang: next }).then(() =>
      qc.invalidateQueries({ queryKey: meQueryKey }),
    );
  };

  return (
    <button
      type="button"
      aria-label={`Language ${lang.toUpperCase()}. Switch to ${next.toUpperCase()}`}
      onClick={switchLang}
      className="inline-flex h-8 items-center gap-1.5 rounded-full border border-border bg-surface
                 px-2.5 text-xs font-bold text-text
                 shadow-[0_2px_0_rgb(var(--color-swan))] transition-transform
                 active:translate-y-0.5 active:shadow-none
                 focus-visible:outline-2 focus-visible:outline-brand"
    >
      <Flag lang={lang} />
      <span className="leading-none">{lang.toUpperCase()}</span>
    </button>
  );
}

/** Tiny CSS flag (deterministic across platforms). ID = red/white; EN = UK red/white/blue. */
function Flag({ lang }: { lang: "id" | "en" }) {
  if (lang === "id") {
    return (
      <span
        className="block h-3 w-4 overflow-hidden rounded-[2px] ring-1 ring-black/10"
        aria-hidden
      >
        <span className="block h-1/2 w-full bg-[#e1352f]" />
        <span className="block h-1/2 w-full bg-white" />
      </span>
    );
  }
  // EN — simplified Union Jack (navy field + red cross)
  return (
    <span
      className="relative block h-3 w-4 overflow-hidden rounded-[2px] bg-[#1d3a8a] ring-1 ring-black/10"
      aria-hidden
    >
      <span className="absolute left-1/2 top-0 h-full w-[3px] -translate-x-1/2 bg-white" />
      <span className="absolute left-0 top-1/2 h-[3px] w-full -translate-y-1/2 bg-white" />
      <span className="absolute left-1/2 top-0 h-full w-[1.5px] -translate-x-1/2 bg-[#e1352f]" />
      <span className="absolute left-0 top-1/2 h-[1.5px] w-full -translate-y-1/2 bg-[#e1352f]" />
    </span>
  );
}

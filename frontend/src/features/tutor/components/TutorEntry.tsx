import { useState } from "react";

import { t, type StringKey } from "@/shared/i18n";
import { cn } from "@/shared/lib/cn";
import { Button3D } from "@/shared/ui/Button3D";
import type { EntryChoice, Level, Scenario } from "@/features/tutor/model/types";

const SELF_OPTIONS: { key: Level; label: StringKey }[] = [
  { key: "beginner", label: "tutor.level.new" },
  { key: "developing", label: "tutor.level.some" },
  { key: "confident", label: "tutor.level.comfy" },
];

/** The light entry sheet (FE 35 §1.1): free talk (1 tap), roleplay, optional capability self-select.
 *  Materials are NOT required — "Free talk" sends no scenario/lesson. */
export function TutorEntry({
  uiLang,
  scenarios,
  onStart,
}: {
  uiLang: "id" | "en";
  scenarios: Scenario[];
  onStart: (c: EntryChoice) => void;
}) {
  const [self, setSelf] = useState<Level | null>(null);

  return (
    <div className="mx-auto flex w-full max-w-sm flex-1 flex-col justify-center gap-6 px-2 py-8">
      <div className="text-center">
        <h1 className="font-display text-2xl font-extrabold text-text">{t(uiLang, "tutor.entry.title")}</h1>
        <p className="mt-1 text-sm text-text-muted">{t(uiLang, "tutor.entry.subtitle")}</p>
      </div>

      <Button3D
        variant="primary"
        className="w-full"
        onClick={() => onStart({ scenarioId: null, selfReport: self })}
      >
        💬 {t(uiLang, "tutor.entry.freeTalk")}
      </Button3D>

      <div className="space-y-2">
        <p className="px-1 text-xs font-semibold uppercase tracking-wide text-text-muted">
          {t(uiLang, "tutor.entry.roleplay")}
        </p>
        <div className="grid gap-2">
          {scenarios.map((s) => (
            <button
              key={s.id}
              type="button"
              onClick={() => onStart({ scenarioId: s.id, selfReport: self })}
              className="rounded-2xl border border-border bg-surface px-4 py-3 text-left text-sm font-semibold text-text
                         transition-colors hover:border-primary focus-visible:outline-2 focus-visible:outline-brand"
            >
              {uiLang === "id" ? s.title_id : s.title_en}
            </button>
          ))}
        </div>
      </div>

      <div className="space-y-2">
        <p className="text-center text-xs text-text-muted">{t(uiLang, "tutor.entry.levelQ")}</p>
        <div className="flex justify-center gap-2">
          {SELF_OPTIONS.map((o) => (
            <button
              key={o.key}
              type="button"
              aria-pressed={self === o.key}
              onClick={() => setSelf((cur) => (cur === o.key ? null : o.key))}
              className={cn(
                "rounded-full px-3.5 py-1.5 text-xs font-semibold transition-colors focus-visible:outline-2 focus-visible:outline-brand",
                self === o.key ? "bg-primary text-white" : "bg-surface-2 text-text-muted hover:text-text",
              )}
            >
              {t(uiLang, o.label)}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}

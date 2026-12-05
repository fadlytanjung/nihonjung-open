import { Moon, Zap } from "lucide-react";

import { t, useLang } from "@/shared/i18n";
import { Card } from "@/shared/ui/Card";

type QuotaKind = "tokens" | "audio";

interface QuotaBlockedCardProps {
  kind: QuotaKind;
  compact?: boolean;
}

export function QuotaBlockedCard({ kind, compact }: QuotaBlockedCardProps) {
  const lang = useLang();
  const titleKey = kind === "tokens" ? "quota.tokensBlocked.title" : "quota.audioBlocked.title";
  const bodyKey = kind === "tokens" ? "quota.tokensBlocked.body" : "quota.audioBlocked.body";

  return (
    <Card elevated padding={compact ? "md" : "lg"} className="w-full text-center">
      <p className="text-4xl" aria-hidden>
        {kind === "tokens" ? "⚡" : "🔇"}
      </p>
      <h2 className="mt-2 font-display text-lg font-extrabold text-text">{t(lang, titleKey)}</h2>
      <p className="mt-2 text-sm leading-relaxed text-text-muted">{t(lang, bodyKey)}</p>
      <p className="mt-3 inline-flex items-center justify-center gap-1.5 text-xs font-semibold text-text-muted">
        <Moon className="size-3.5" aria-hidden />
        {t(lang, "quota.comeBackTomorrow")}
      </p>
    </Card>
  );
}

/** Inline banner for pages that stay usable without AI (e.g. basic kanji review). */
export function QuotaBanner({ kind }: { kind: QuotaKind }) {
  const lang = useLang();
  const titleKey = kind === "tokens" ? "quota.tokensBlocked.title" : "quota.audioBlocked.title";

  return (
    <div
      className="flex items-start gap-2 rounded-[var(--radius-lg)] border border-warning/40 bg-warning/10 px-3 py-2.5 text-sm"
      role="status"
    >
      <Zap className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
      <div>
        <p className="font-semibold text-text">{t(lang, titleKey)}</p>
        <p className="text-text-muted">{t(lang, "quota.comeBackTomorrow")}</p>
      </div>
    </div>
  );
}

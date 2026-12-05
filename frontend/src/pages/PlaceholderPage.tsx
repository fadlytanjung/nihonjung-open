import { Link } from "react-router-dom";

import { useQuota } from "@/entities/user/useMe";
import { t, useLang, type StringKey } from "@/shared/i18n";
import { Button } from "@/shared/ui/Button";
import { Card } from "@/shared/ui/Card";
import { QuotaBlockedCard } from "@/shared/ui/QuotaBlockedCard";

interface PlaceholderPageProps {
  titleKey: StringKey;
  descKey?: StringKey;
  /** When true, show the quota wall instead of the roadmap placeholder (online-only features). */
  requiresTokens?: boolean;
}

export function PlaceholderPage({ titleKey, descKey, requiresTokens }: PlaceholderPageProps) {
  const lang = useLang();
  const { tokensExhausted } = useQuota();

  if (requiresTokens && tokensExhausted) {
    return (
      <div className="flex flex-col items-center gap-6 py-12 text-center">
        <QuotaBlockedCard kind="tokens" />
        <Link to="/">
          <Button variant="ghost">{t(lang, "placeholder.back")}</Button>
        </Link>
      </div>
    );
  }

  return (
    <div className="flex flex-col items-center gap-6 py-12 text-center">
      <Card elevated padding="lg" className="w-full max-w-xs">
        <p className="font-display text-5xl" aria-hidden>
          🚧
        </p>
        <h1 className="mt-3 font-display text-xl font-extrabold text-text">{t(lang, titleKey)}</h1>
        <p className="mt-2 text-sm text-text-muted">
          {t(lang, descKey ?? "placeholder.default")}
        </p>
      </Card>
      <Link to="/">
        <Button variant="ghost">{t(lang, "placeholder.back")}</Button>
      </Link>
    </div>
  );
}

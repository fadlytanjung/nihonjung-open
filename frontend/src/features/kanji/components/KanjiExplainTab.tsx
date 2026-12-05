import type { KanjiExplainResponse } from "@/entities/kanji/api";
import { RichJaText } from "@/features/kanji/components/RichJaText";
import { spacedRomaji, toRomaji } from "@/shared/lib/romaji";
import { t } from "@/shared/i18n";
import { Button } from "@/shared/ui/Button";
import { QuotaBlockedCard } from "@/shared/ui/QuotaBlockedCard";
import { Spinner } from "@/shared/ui/Spinner";
import { cn } from "@/shared/lib/cn";

interface KanjiExplainTabProps {
  data: KanjiExplainResponse | undefined;
  isLoading: boolean;
  uiLang: string;
  blocked?: boolean;
  /** The request failed (not "nothing to show") — offer Retry (spec 001, AC-001-9). */
  isError?: boolean;
  onRetry?: () => void;
}

type Accent = "amber" | "sky" | "primary" | "violet";

const ACCENT: Record<Accent, { bar: string; chip: string }> = {
  amber: { bar: "bg-warning", chip: "bg-warning/10 text-warning" },
  sky: { bar: "bg-voice", chip: "bg-voice/10 text-voice" },
  primary: { bar: "bg-primary", chip: "bg-primary/10 text-primary" },
  violet: { bar: "bg-[#a560e8]", chip: "bg-[#a560e8]/10 text-[#a560e8]" },
};

function Section({
  icon,
  title,
  accent,
  children,
}: {
  icon: string;
  title: string;
  accent: Accent;
  children: React.ReactNode;
}) {
  const a = ACCENT[accent];
  return (
    <section className="relative overflow-hidden rounded-[var(--radius-lg)] border border-border bg-surface-2 p-4 pl-5">
      <span className={cn("absolute inset-y-0 left-0 w-1.5", a.bar)} aria-hidden />
      <h3 className="mb-2 inline-flex items-center gap-2 font-display text-base font-extrabold text-text">
        <span className={cn("grid size-7 place-items-center rounded-full text-sm", a.chip)} aria-hidden>
          {icon}
        </span>
        {title}
      </h3>
      <div className="text-base leading-relaxed text-text">{children}</div>
    </section>
  );
}

function ReadingHintLine({ hint }: { hint: string }) {
  const parts = hint.split("·").map((p) => p.trim());
  return (
    <p className="mb-2 text-base text-text-muted">
      {parts.map((part, i) => {
        const m = part.match(/^(音|訓)\s*(.+)$/);
        if (!m) return <span key={i}>{part}</span>;
        const [, label, kana] = m;
        const romaji = toRomaji(kana);
        return (
          <span key={i}>
            {i > 0 && " · "}
            <span className="font-semibold">{label} </span>
            <span className="jp">{kana}</span>
            {romaji && <span className="font-sans text-text-muted"> ({romaji})</span>}
          </span>
        );
      })}
    </p>
  );
}

export function KanjiExplainTab({
  data,
  isLoading,
  uiLang,
  blocked,
  isError,
  onRetry,
}: KanjiExplainTabProps) {
  if (blocked) {
    return <QuotaBlockedCard kind="tokens" compact />;
  }

  if (isLoading) {
    return (
      <div className="flex justify-center py-10">
        <Spinner size="md" />
      </div>
    );
  }

  if (!data && isError) {
    return (
      <div className="flex flex-col items-center gap-3 py-8 text-center" role="alert">
        <p className="text-base text-text-muted">{t(uiLang, "study.explainFailed")}</p>
        {onRetry && (
          <Button variant="ghost" size="sm" onClick={onRetry}>
            {t(uiLang, "common.retry")}
          </Button>
        )}
      </div>
    );
  }

  if (!data) {
    return (
      <p className="py-8 text-center text-base text-text-muted">{t(uiLang, "study.explainEmpty")}</p>
    );
  }

  return (
    <div
      className={cn(
        "flex flex-col gap-3",
        !data.grounded && "rounded-[var(--radius-lg)] border border-warning/30 p-1",
      )}
    >
      {!data.grounded && (
        <p className="px-2 text-sm text-warning">
          {uiLang === "id"
            ? "Sebagian dari data kartu — belum terhubung ke semua materi kamu."
            : "Partly from card data — not all material links yet."}
        </p>
      )}

      <div className="rounded-[var(--radius-lg)] border border-success/25 bg-success/5 px-4 py-3">
        <p className="font-display text-xl font-extrabold text-text">{data.headline}</p>
        <p className="mt-1 text-base leading-relaxed text-text">{data.meaning_summary}</p>
      </div>

      <Section icon="🧠" accent="amber" title={uiLang === "id" ? "Cara ingat" : "Mnemonic"}>
        <p>{data.mnemonic}</p>
      </Section>

      <Section icon="🔤" accent="sky" title={uiLang === "id" ? "Cara baca" : "Readings"}>
        <ReadingHintLine hint={data.reading_hint} />
        <RichJaText text={data.reading_guide} />
        {data.usage_notes && (
          <RichJaText text={data.usage_notes} className="mt-2 text-text-muted" />
        )}
      </Section>

      {data.sample_words.length > 0 && (
        <Section icon="📘" accent="primary" title={uiLang === "id" ? "Contoh kata" : "Sample words"}>
          <ul className="space-y-3">
            {data.sample_words.map((w) => (
              <li key={`${w.surface}-${w.reading}`} className="leading-relaxed">
                <p>
                  <span aria-hidden>{w.icon} </span>
                  <span className="jp text-lg font-semibold">{w.surface}</span>
                  <span className="jp text-text-muted"> · {w.reading}</span>
                </p>
                <p className="text-sm text-text-muted">
                  {spacedRomaji(w.reading, w.romaji)} — {w.gloss}
                </p>
              </li>
            ))}
          </ul>
        </Section>
      )}

      {data.sample_sentences.length > 0 && (
        <Section icon="💬" accent="violet" title={uiLang === "id" ? "Contoh kalimat" : "Sample sentences"}>
          <ul className="space-y-3">
            {data.sample_sentences.map((s, i) => (
              <li key={i} className="leading-relaxed">
                <p className="jp text-base font-semibold">
                  <span aria-hidden>{s.icon} </span>
                  {s.ja}
                </p>
                {s.furigana && <p className="jp text-sm text-text-muted">{s.furigana}</p>}
                <p className="text-sm text-text-muted">{spacedRomaji(s.furigana ?? s.ja, s.romaji)}</p>
                <p className="text-sm text-text">{s.gloss}</p>
              </li>
            ))}
          </ul>
        </Section>
      )}

      {data.explanation && (
        <p className="text-base leading-relaxed text-text-muted">{data.explanation}</p>
      )}
    </div>
  );
}

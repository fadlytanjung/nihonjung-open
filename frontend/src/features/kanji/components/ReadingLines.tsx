import { useState } from "react";

import { toRomaji } from "@/shared/lib/romaji";
import { cn } from "@/shared/lib/cn";

interface ReadingLinesProps {
  onYomi: string[];
  kunYomi: string[];
  highlight?: string | null;
  uiLang?: string;
}

type Kind = "on" | "kun";

const INFO: Record<string, Record<Kind, { title: string; body: string }>> = {
  en: {
    kun: {
      title: "訓 kun-yomi — native reading",
      body: "The original Japanese reading. Used when the kanji stands alone or with okurigana (e.g. 人 → ひと).",
    },
    on: {
      title: "音 on-yomi — borrowed reading",
      body: "The reading adapted from Chinese. Used mostly in compound words (e.g. 人 → じん in 中国人).",
    },
  },
  id: {
    kun: {
      title: "訓 kun-yomi — bacaan asli",
      body: "Bacaan asli Jepang. Dipakai saat kanji berdiri sendiri atau dengan okurigana (mis. 人 → ひと).",
    },
    on: {
      title: "音 on-yomi — bacaan serapan",
      body: "Bacaan serapan dari Tiongkok. Banyak dipakai pada kata majemuk (mis. 人 → じん di 中国人).",
    },
  },
};

export function ReadingLines({ onYomi, kunYomi, highlight, uiLang = "en" }: ReadingLinesProps) {
  const hl = highlight ? normalize(highlight) : null;
  const [open, setOpen] = useState<Kind | null>(null);
  const lang = uiLang === "id" ? "id" : "en";

  const toggle = (k: Kind) => setOpen((cur) => (cur === k ? null : k));

  return (
    <div className="space-y-2 text-center">
      {onYomi.length > 0 && (
        <ReadingRow
          kind="on"
          label="音"
          readings={onYomi}
          hl={hl}
          open={open === "on"}
          info={INFO[lang].on}
          onToggle={() => toggle("on")}
        />
      )}
      {kunYomi.length > 0 && (
        <ReadingRow
          kind="kun"
          label="訓"
          readings={kunYomi}
          hl={hl}
          open={open === "kun"}
          info={INFO[lang].kun}
          onToggle={() => toggle("kun")}
        />
      )}
      {onYomi.length === 0 && kunYomi.length === 0 && <p className="text-text-muted">—</p>}
    </div>
  );
}

function ReadingRow({
  kind,
  label,
  readings,
  hl,
  open,
  info,
  onToggle,
}: {
  kind: Kind;
  label: string;
  readings: string[];
  hl: string | null;
  open: boolean;
  info: { title: string; body: string };
  onToggle: () => void;
}) {
  const dot = kind === "on" ? "bg-voice" : "bg-primary";
  return (
    <div className="relative flex flex-col items-center">
      <div className="flex flex-wrap items-center justify-center gap-x-1.5 gap-y-1">
        <button
          type="button"
          onClick={onToggle}
          aria-expanded={open}
          aria-label={info.title}
          className={cn(
            "inline-flex items-center gap-1 rounded-full px-1.5 py-0.5 font-sans text-sm font-semibold transition-colors",
            open ? "bg-surface-2 text-text" : "text-text-muted hover:text-text",
          )}
        >
          <span className={cn("size-1.5 rounded-full", dot)} aria-hidden />
          {label}
        </button>
        {readings.map((r, i) => (
          <ReadingChip key={i} reading={r} highlight={hl} />
        ))}
      </div>
      {open && (
        <span
          role="tooltip"
          className="absolute top-full z-10 mt-1 w-60 rounded-[var(--radius-lg)] border border-border bg-surface px-3 py-2 text-left text-xs shadow-lg"
        >
          <span className="block font-semibold text-text">{info.title}</span>
          <span className="mt-0.5 block leading-relaxed text-text-muted">{info.body}</span>
        </span>
      )}
    </div>
  );
}

function ReadingChip({ reading, highlight }: { reading: string; highlight: string | null }) {
  const isHl = highlight && normalize(reading) === highlight;
  const romaji = toRomaji(reading);
  return (
    <span
      className={cn(
        "inline-flex items-baseline gap-1 whitespace-nowrap rounded-md px-2 py-0.5 text-base leading-relaxed",
        isHl ? "bg-success/10 font-bold text-success" : "bg-surface-2 text-text",
      )}
    >
      <span className="jp">{reading}</span>
      {romaji && romaji !== reading && (
        <span className="font-sans text-xs font-medium text-text-muted">{romaji}</span>
      )}
    </span>
  );
}

function normalize(s: string): string {
  return [...s]
    .map((ch) => {
      const c = ch.codePointAt(0)!;
      if (c >= 0x30a1 && c <= 0x30f6) return String.fromCodePoint(c - 0x60);
      return ch;
    })
    .join("");
}

import type { LucideIcon } from "lucide-react";
import { Flame, Target, Trophy, Zap } from "lucide-react";
import type { ReactNode } from "react";

import { cn } from "@/shared/lib/cn";

/** Warm fire palette — matches the streak calendar + legacy hero flame. */
export const FIRE_GRADIENT = {
  chip: "bg-[#FF9D00]/12 ring-1 ring-[#FF7A00]/35",
  value: "text-[#F57600]",
  iconFrom: "#FF5A00",
  iconMid: "#FF9D00",
  iconTo: "#FFD83D",
} as const;

/** Progress palette — same primary→success as the token usage meter. */
export const XP_GRADIENT = {
  chip: "bg-gradient-to-br from-primary/18 to-success/18 ring-1 ring-success/35",
  value: "bg-gradient-to-r from-primary to-success bg-clip-text text-transparent",
  iconFrom: "var(--primary)",
  iconTo: "var(--success)",
} as const;

/** Icon chip tones — semantic tokens from `design-tokens.css` (doc 03). */
export const overviewTone = {
  xp: {
    chip: XP_GRADIENT.chip,
    icon: "text-success",
    value: XP_GRADIENT.value,
  },
  streakActive: {
    chip: FIRE_GRADIENT.chip,
    icon: "text-[#FF9D00]",
    value: FIRE_GRADIENT.value,
  },
  streakAtRisk: {
    chip: "bg-warning/15 ring-1 ring-warning/35",
    icon: "text-warning",
    value: "text-warning",
  },
  streakBroken: {
    chip: "bg-surface-2 ring-1 ring-border",
    icon: "text-text-muted",
    value: "text-text-muted",
  },
  daily: {
    chip: "bg-primary/15 ring-1 ring-primary/35",
    icon: "text-primary",
    value: "text-primary",
  },
  record: {
    chip: "bg-secondary/18 ring-1 ring-secondary/40",
    icon: "text-secondary",
    value: "text-secondary",
  },
} as const;

export type OverviewToneKey = keyof typeof overviewTone;

function SvgGradientDefs() {
  return (
    <svg width="0" height="0" className="absolute" aria-hidden>
      <defs>
        <linearGradient id="overview-fire-grad" x1="0" y1="1" x2="0" y2="0">
          <stop offset="0%" stopColor={FIRE_GRADIENT.iconFrom} />
          <stop offset="55%" stopColor={FIRE_GRADIENT.iconMid} />
          <stop offset="100%" stopColor={FIRE_GRADIENT.iconTo} />
        </linearGradient>
        <linearGradient id="overview-xp-grad" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor={XP_GRADIENT.iconFrom} />
          <stop offset="100%" stopColor={XP_GRADIENT.iconTo} />
        </linearGradient>
      </defs>
    </svg>
  );
}

/** One Duo-style overview cell: tinted icon tile + bold value. */
export function OverviewStat({
  icon,
  value,
  sublabel,
  tone,
  valueClass,
  ariaLabel,
}: {
  icon: ReactNode;
  value: string;
  sublabel?: string;
  tone: (typeof overviewTone)[OverviewToneKey];
  valueClass?: string;
  ariaLabel?: string;
}) {
  return (
    <div className="flex min-w-0 items-center gap-2.5" aria-label={ariaLabel ?? value}>
      <div
        className={cn(
          "grid size-10 shrink-0 place-items-center rounded-xl shadow-[inset_0_1px_0_rgba(255,255,255,0.06)]",
          tone.chip,
        )}
        aria-hidden
      >
        {icon}
      </div>
      <div className="min-w-0">
        <p
          className={cn(
            "truncate font-display text-base font-extrabold leading-tight tabular-nums",
            valueClass ?? tone.value,
          )}
        >
          {value}
        </p>
        {sublabel ? (
          <p className="truncate text-xs font-medium text-text-muted">{sublabel}</p>
        ) : null}
      </div>
    </div>
  );
}

function ToneIcon({
  icon: Icon,
  tone,
  fill = false,
  strokeWidth = 2,
  paintUrl,
}: {
  icon: LucideIcon;
  tone: (typeof overviewTone)[OverviewToneKey];
  fill?: boolean;
  strokeWidth?: number;
  paintUrl?: string;
}) {
  const paint = paintUrl ? { fill: paintUrl, stroke: paintUrl } : { fill: fill ? "currentColor" : "none" };
  return (
    <Icon
      className={cn("size-5", !paintUrl && tone.icon)}
      {...paint}
      strokeWidth={strokeWidth}
      aria-hidden
    />
  );
}

/** Preset icons wired to design-guide tones (Dashboard OVERVIEW grid). */
export const OverviewIcons = {
  xp: () => (
    <ToneIcon icon={Zap} tone={overviewTone.xp} fill strokeWidth={0} paintUrl="url(#overview-xp-grad)" />
  ),
  streak: (state: "active" | "at_risk" | "broken") => {
    const tone =
      state === "active" ? overviewTone.streakActive
        : state === "at_risk" ? overviewTone.streakAtRisk
        : overviewTone.streakBroken;
    if (state === "active") {
      return (
        <ToneIcon
          icon={Flame}
          tone={tone}
          fill
          strokeWidth={1.5}
          paintUrl="url(#overview-fire-grad)"
        />
      );
    }
    return <ToneIcon icon={Flame} tone={tone} fill={false} strokeWidth={1.75} />;
  },
  daily: () => <ToneIcon icon={Target} tone={overviewTone.daily} />,
  record: () => <ToneIcon icon={Trophy} tone={overviewTone.record} strokeWidth={2.25} />,
};

/** 2×2 stat grid — XP · streak · daily cards · best run (Duolingo profile OVERVIEW pattern). */
export function OverviewStatsGrid({ children }: { children: ReactNode }) {
  return (
    <>
      <SvgGradientDefs />
      <div className="grid grid-cols-2 gap-x-4 gap-y-3">{children}</div>
    </>
  );
}

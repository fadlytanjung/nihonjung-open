# frontend/18 — Feature: Dashboard (Home)

> The home screen + the gamification surface (F13 learner view): streak 🔥, genki ⚡, the
> daily-goal ring, 級/段 rank, Jun the mascot, weekly stats, and the one-tap "Review N cards"
> habit anchor. Consumes `GET /dashboard`
> ([`backend/docs/15-rest-library-admin-dashboard.md`](../../backend/docs/15-rest-library-admin-dashboard.md))
> — now extended with `xp/streak/rank/daily_goal`. Mechanics:
> [`25-motion-and-gamification.md`](25-motion-and-gamification.md). Wireframe:
> [`26-wireframes-and-ux-flows.md`](26-wireframes-and-ux-flows.md) §2.

---

## 1. Screen (implemented slice)

The **profile/home** card uses a Duolingo-style **OVERVIEW** grid (icon tile + bold value per
cell) — not a stacked corner badge or raw 級 rank on this card. Reference: learner profile
OVERVIEW (⚡ total XP · 🔥 streak days · daily goal · best run).

```text
┌──────────────────────────────┐
│ 🔥12   ⚡580/600   ID/EN    ◑ │   TopBar (streak · genki · lang · profile)
├──────────────────────────────┤
│   (avatar)  Budi             │   profile header (implemented)
│                              │
│   OVERVIEW                   │   uppercase section label
│   ┌────────────┬────────────┐│
│   │ ⚡ 545 XP  │ 🔥 2 days  ││   2×2 grid — icon chip + bold value
│   │ +30 today  │ On fire    ││   optional sublabel per cell
│   ├────────────┼────────────┤│
│   │ ◎ 0 / 15   │ 🏆 2 Best  ││   daily cards · streak record
│   │ cards today│ record     ││
│   └────────────┴────────────┘│
│   THIS WEEK                  │
│   M  T  W  T  F  S  S        │   streak calendar (Mon→Sun)
│   🔥 ·  🔥 ·  ·  ·  🔥  ·    │
│                              │
│   TODAY'S USAGE              │   quota meters (tokens · audio)
│   …                          │   admin-only: per-operation breakdown rows
├──────────────────────────────┤
│  🎤  🈂  ㊐  📖  🧑           │   tab bar
└──────────────────────────────┘
```

**Planned (not yet on home):** Jun mascot hero, daily-goal ring, 級 rank badge, Review CTA,
stat tiles — see §8.

---

## 1b. Screen (full vision — later)

```text
┌──────────────────────────────┐
│ 🔥12   ⚡580/600   ID/EN    ◑ │   TopBar (streak · genki · lang · profile)
├──────────────────────────────┤
│   ( Jun )   おかえり！         │   mascot greets
│   ┌──── Daily goal ───────┐  │
│   │   ◜◝   72%            │  │   ring (animated)
│   │  ◟  ◞  18 / 25 XP     │  │
│   └──────────────────────┘  │
│   級 5級  ▓▓▓▓▓░░  → 4級      │   rank progress
│   ╔══════════════════════╗   │
│   ║  ▶  Review 24 cards  ║   │   3D primary CTA
│   ╚══════════════════════╝   │
│   [  Speak  ]  [ Translate ] │
│   This week                  │
│   ┌────┬────┬────┬────┐      │
│   │㊐182│文18 │声36m│読 5 │      │   stat tiles (count-up)
│   └────┴────┴────┴────┘      │
├──────────────────────────────┤
│  🎤  🈂  ㊐  📖  🧑           │   tab bar
└──────────────────────────────┘
```

---

## 2. Slice

```
features/dashboard/
├── OverviewStats.tsx           # Duo-style OVERVIEW grid cells (implemented)
├── DashboardPage.tsx           # lives in pages/DashboardPage.tsx today
├── components/
│   ├── TopBar.tsx              # streak flame · genki meter · LangToggle · profile
│   ├── DailyGoalRing.tsx       # SVG ring, stroke-dashoffset animated
│   ├── RankBadge.tsx           # 級/段 + progress to next
│   ├── ReviewCta.tsx           # the big 3D "Review N cards"
│   ├── StatTiles.tsx           # kanji/grammar/voice/reading (count-up)
│   └── MascotHero.tsx          # Jun (idle), greeting by name + time of day
└── hooks/useDashboard.ts       # GET /dashboard
```

### 2.1 Overview grid (Duolingo profile pattern)

Implemented on `DashboardPage` via `OverviewStats.tsx`. Each cell:

| Cell | Icon | Color token | Data | Sublabel |
|------|------|-------------|------|----------|
| Total XP | ⚡ `Zap` (filled) | `primary → success` gradient (token meter) | `dashboard.total_xp` | `+N XP today` when `xp_today > 0` |
| Streak | 🔥 `Flame` | orange→amber→yellow fire gradient when active | `dashboard.streak` + localized days | status line |
| Daily goal | ◎ `Target` | `--primary` (brand blue) | `cards_done_today / daily_goal` | localized "cards today" |
| Best run | 🏆 `Trophy` | `--secondary` (violet rank) | `streak_best` + Best | "Streak record" |

Each chip: tinted fill + `ring-1` border + subtle inset highlight — tokens from
[`03-design-system.md`](03-design-system.md) / `design-tokens.css` (not legacy bee/grape names).

```tsx
// features/dashboard/OverviewStats.tsx — tone preset + icon
export const overviewTone = {
  xp: { chip: "bg-warning/20 ring-warning/40", icon: "text-warning", ... },
  streakActive: { chip: "bg-accent/20 ring-accent/40", icon: "text-accent", ... },
  daily: { chip: "bg-primary/15 ring-primary/35", icon: "text-primary", ... },
  record: { chip: "bg-secondary/18 ring-secondary/40", icon: "text-secondary", ... },
};
<OverviewStat icon={<OverviewIcons.xp />} tone={overviewTone.xp} value={`${fmtNum(totalXp)} XP`} />
```

---

## 3. Data + derived gamification

```tsx
// features/dashboard/hooks/useDashboard.ts
import { useQuery } from "@tanstack/react-query";
import { api } from "@/shared/api/client";
import { qk } from "@/shared/api/queryKeys";
import { rankFor } from "@/entities/gamification/rank";

export function useDashboard() {
  const q = useQuery({ queryKey: qk.dashboard(), queryFn: () => api.get("/dashboard") });
  const d = q.data;
  return {
    ...q,
    rank: d ? rankFor(d.xp) : undefined,                 // xp → 級/段 label + pct (client-derived)
    goalPct: d ? Math.min(1, d.reviewedToday / d.dailyGoal) : 0,
  };
}
```

`/dashboard` is the authoritative source for `total_xp`, `xp_today`, `streak`, `daily_goal`
(server-computed, [`backend/docs/33`](../../backend/docs/33-streak-and-activity.md)); the client
maps `total_xp` → 級 rank only on dedicated rank UI (not the Overview card). Persisted to
IndexedDB so the home renders offline (read-only).

---

## 4. Daily-goal ring (Motion SVG)

```tsx
// features/dashboard/components/DailyGoalRing.tsx
import { motion } from "motion/react";
export function DailyGoalRing({ pct, reviewed, goal }: { pct: number; reviewed: number; goal: number }) {
  const R = 52, C = 2 * Math.PI * R;
  return (
    <svg viewBox="0 0 120 120" className="size-32" role="img" aria-label={`${Math.round(pct*100)}% of daily goal`}>
      <circle cx="60" cy="60" r={R} fill="none" stroke="rgb(var(--color-swan))" strokeWidth="12" />
      <motion.circle cx="60" cy="60" r={R} fill="none" stroke="rgb(var(--color-owl))" strokeWidth="12"
        strokeLinecap="round" transform="rotate(-90 60 60)"
        strokeDasharray={C} initial={{ strokeDashoffset: C }}
        animate={{ strokeDashoffset: C * (1 - pct) }} transition={{ duration: 0.9, ease: [0.16,1,0.3,1] }} />
      <text x="60" y="58" textAnchor="middle" className="fill-text font-display text-xl">{Math.round(pct*100)}%</text>
      <text x="60" y="78" textAnchor="middle" className="fill-text-muted text-[10px]">{reviewed}/{goal} XP</text>
    </svg>
  );
}
```
Reduced-motion: ring renders at final offset instantly (no sweep).

---

## 5. TopBar — streak + genki

- **Streak 🔥** = `dashboard.streak`; tapping shows a small calendar + "freeze" grace note.
  Milestone (7/30/100) plays ember confetti once. A streak day = ≥1 qualifying activity
  (kanji/grammar review or speaking/tutor/translator session) in the user's local day — the
  flame is independent of XP. Definition + computation: [`backend/docs/33`](../../backend/docs/33-streak-and-activity.md).
- **Genki ⚡** = remaining audio quota as an energy bar (from `/me` quota); drains during
  voice/translator, refills daily. Friendly framing of the cost cap
  ([`25`](25-motion-and-gamification.md) §5) — turns red near 0 with "rest & refill tomorrow".
- **LangToggle** ID/EN ([`11-i18n.md`](11-i18n.md)); **profile** opens settings.

---

## 6. Stat tiles + CTA
- Tiles **count up** on mount (Motion number tween; reduced-motion → final value).
- **`ReviewCta`** is the single biggest 3D button; label localizes the due count; disabled
  state ("All caught up! 🎉" + Jun nap) when `dueToday === 0`.
- Secondary `[Speak] [Translate]` 3D ghost buttons.

## 7. Acceptance criteria (F13, story 5-1)
| AC | Test |
|----|------|
| Shows due/reviewed, retention, kanji/grammar/voice, error themes | `DashboardPage.test` |
| Streak Overview grid + week calendar render from `/dashboard` | `DashboardPage.test` |
| Overview XP uses bee ⚡ icon; no 級 on overview card | visual / a11y review |
| Renders offline from cache | e2e `dashboard.offline.spec` |
| Reduced-motion: no sweeps/count-ups, parity | `a11y.reducedmotion.test` |

## 8. Open questions / to verify
- Exact daily-goal default + how the user changes it.
- Whether genki shows tokens too or audio only (audio is the felt constraint).

---

## 8b. Admin usage breakdown (implemented)

When `GET /me` returns `role === "admin"`, `quota.breakdown` lists today's metered operations
(`content_generation`, `material_ingest`, `exercise_improve`, `kanji_explain`, …). The dashboard
renders sub-rows under each quota meter (`DashboardPage` → `BreakdownRows`). Learners receive
`breakdown: []` — aggregate meters only. See [`backend/docs/12-security-and-quota.md`](../../backend/docs/12-security-and-quota.md).

> Admin console: [`34-admin-console.md`](34-admin-console.md). Legacy mobile cost panel spec:
> [`19-feature-admin.md`](19-feature-admin.md) (Ringkasan not built). Gamification spec:
> [`25-motion-and-gamification.md`](25-motion-and-gamification.md).

# frontend/03 — Design System

> Tokens, Tailwind config, and the component primitives every feature composes. Goals:
> a **playful, tactile, motivating** study UI (Duolingo-inspired, Japanese-themed) that still
> respects the content; first-class **Japanese typography + furigana**; bilingual (ID/EN)
> layouts that don't break on longer Indonesian strings; mobile-first (it's a phone PWA);
> accessible and dark-mode native. The **motion + gamification** layer (3D buttons, springs,
> streaks, mascot) is specified in [`25-motion-and-gamification.md`](25-motion-and-gamification.md).

> **Design direction:** chunky rounded shapes, a vibrant semantic palette, and tactile
> feedback make daily study feel rewarding — momentum beats minimalism for a habit app. We
> keep it tasteful and accessible (reduced-motion, contrast, focus all first-class).

---

## 1. Design principles

1. **Delightful + tactile.** Chunky 3D buttons, springy feedback, celebrations on wins —
   the app should feel *good to touch* and reward showing up (see [`25`](25-motion-and-gamification.md)).
2. **Content still leads.** Japanese text + the current task remain the hero; chrome is
   playful but recedes; animation conveys delight, never required information.
3. **Thumb-reachable.** Primary actions (talk, rate card, next) sit in the bottom third on
   mobile, as big 3D buttons.
4. **Vibrant, semantic color.** A bright brand (owl green = go/correct) + a named semantic
   palette; success/warn/error and SRS ratings/quota each map to a fixed hue.
5. **Furigana is a typographic feature, not an afterthought** — proper `<ruby>` with sane
   spacing and a global on/off/smart mode.
6. **Bilingual-safe.** Components never assume English length; truncation + wrapping rules
   are defined.
7. **Accessible by construction.** Every playful effect has a non-animated fallback; WCAG-AA
   contrast; visible focus; `prefers-reduced-motion` honored ([`24`](24-accessibility-and-performance.md)).

---

## 2. Design tokens

Tokens are the single source of truth, expressed as CSS variables and surfaced to Tailwind
v4 via `@theme`. Semantic names (not raw colors) are used in components.

```css
/* src/index.css */
@import "tailwindcss";

@theme {
  /* ── playful named palette (RGB triplets, Duolingo-style) ──
     Used by the 3D button + gamification components via rgb(var(--color-x)).
     Each interactive color has an `-edge` (darker) shade = the button's 3D base. */
  --color-owl:        88 204 2;     --color-owl-edge:    88 167 0;    /* primary · go/correct */
  --color-sky:        28 176 246;   --color-sky-edge:    24 153 214;  /* secondary · info/links */
  --color-coral:      255 90 95;    --color-coral-edge:  234 43 43;   /* error/again */
  --color-bee:        255 200 0;    --color-bee-edge:    230 167 0;   /* streak/reward/gold */
  --color-fox:        255 150 0;    --color-fox-edge:    217 110 0;   /* warning/hard, genki */
  --color-grape:      167 120 255;  --color-grape-edge:  130 78 230;  /* rank/special */
  --color-snow:       255 255 255;
  --color-swan:       229 229 229;  /* disabled edge / hairlines */
  --color-eel:        75 75 75;     /* dark text on light */

  /* ── color: brand + semantic (light) ── */
  --color-bg:            oklch(0.99 0.005 250);
  --color-surface:       oklch(0.97 0.008 250);
  --color-surface-2:     oklch(0.94 0.01 250);
  --color-text:          oklch(0.25 0.02 260);
  --color-text-muted:    oklch(0.55 0.02 260);
  --color-border:        oklch(0.90 0.01 260);
  --color-brand:         oklch(0.72 0.20 135);  /* owl green — go/correct/primary */
  --color-brand-contrast:oklch(0.99 0 0);
  --color-accent:        oklch(0.70 0.15 240);  /* sky blue — secondary */
  --color-success:       oklch(0.65 0.15 150);
  --color-warning:       oklch(0.78 0.15 80);
  --color-error:         oklch(0.60 0.20 25);
  --color-info:          oklch(0.62 0.13 250);

  /* ── SRS rating colors (again/hard/good/easy) ── */
  --color-rate-again:    oklch(0.60 0.20 25);
  --color-rate-hard:     oklch(0.74 0.15 60);
  --color-rate-good:     oklch(0.68 0.14 150);
  --color-rate-easy:     oklch(0.66 0.13 220);

  /* ── typography ── */
  --font-display: "Baloo 2", "Nunito", "Inter", sans-serif;  /* chunky rounded — headings, buttons, big numbers */
  --font-sans: "Inter", "Noto Sans", system-ui, sans-serif;
  --font-jp:   "Noto Sans JP", "Hiragino Sans", "Yu Gothic", sans-serif;
  --font-mono: "JetBrains Mono", ui-monospace, monospace;

  /* ── radius / spacing / elevation ── */
  --radius-sm: 0.375rem; --radius-md: 0.625rem; --radius-lg: 1rem;
  --radius-xl: 1.25rem;                       /* chunky — 3D buttons, cards, sheets */
  --radius-full: 999px;
  --shadow-card: 0 1px 2px oklch(0 0 0 / 0.06), 0 4px 16px oklch(0 0 0 / 0.06);

  /* ── motion ── */
  --ease-out: cubic-bezier(0.16, 1, 0.3, 1);
  --dur-fast: 120ms; --dur-base: 200ms;
}

/* dark theme overrides */
@media (prefers-color-scheme: dark) {
  :root {
    --color-bg:        oklch(0.20 0.02 260);
    --color-surface:   oklch(0.24 0.02 260);
    --color-surface-2: oklch(0.28 0.02 260);
    --color-text:      oklch(0.95 0.01 260);
    --color-text-muted:oklch(0.70 0.02 260);
    --color-border:    oklch(0.34 0.02 260);
    --color-brand:     oklch(0.70 0.15 30);
  }
}

@media (prefers-reduced-motion: reduce) {
  * { animation: none !important; transition: none !important; }
}
```

Components reference tokens through Tailwind utilities (`bg-surface`, `text-muted`,
`text-brand`) — never hard-coded hex.

---

## 3. Typography & furigana

```css
/* Japanese runs opt into the JP stack + ruby styling */
.jp { font-family: var(--font-jp); line-height: 2; }   /* extra leading for ruby */
ruby { ruby-align: center; }
rt   { font-size: 0.55em; color: var(--color-text-muted); user-select: none; }

/* "smart" mode hides ruby the learner already knows (data-known set by reader logic) */
rt[data-known="true"] { visibility: hidden; }
```

Type scale (fluid, mobile-first):

| Token | Use | Size |
|-------|-----|------|
| `display` | Kanji glyph on a card | `clamp(4rem, 18vw, 7rem)` |
| `h1` | page title | `1.5rem` |
| `h2` | section | `1.25rem` |
| `body` | default | `1rem` |
| `jp-lead` | sentence under study | `1.375rem`, `.jp` |
| `caption` | glosses, source chips | `0.8125rem`, muted |

---

## 4. Component inventory (`shared/ui/`)

Primitives every feature composes. Each ships with variants, a11y, and a test.

| Component | Purpose | Key props / notes |
|-----------|---------|-------------------|
| `Button` | actions | `variant: primary\|ghost\|danger`, `size`, `loading`, full-width on mobile |
| `IconButton` | compact action | requires `aria-label` |
| `Card` | surface container | `padding`, `elevated` |
| `Sheet` | bottom sheet (mobile-first modal) | feedback, define popover, confirm |
| `Toast` | transient feedback | success/error/info; queued via store |
| `Tabs` | mode switch (e.g. furigana off/all/smart) | keyboard arrows |
| `Segmented` | rating bar base | used by `RatingBar` |
| `Spinner` / `Skeleton` | loading | route + query loading states |
| `Badge` | status (quota, source.status) | semantic color |
| `ProgressRing` | retention %, quota used | `value 0..1` |
| `EmptyState` | no-data | icon + localized copy + CTA |
| `LangToggle` | ID/EN switch | writes `users.ui_lang` |
| `MicButton` | talk control | states: idle/listening/sending/error; pulse honors reduced-motion |
| `FuriganaText` | render JP + ruby | mode-aware; lazy kuroshiro |
| `SourceChip` | citation chip | file · page · lesson; opens source |

> **Primary action = the 3D button.** The chunky, tactile `Button3D` (pure-CSS press,
> Duolingo-style) is the primary control and is specified in
> [`25-motion-and-gamification.md`](25-motion-and-gamification.md) §3. The token-driven flat
> `Button` below remains for **secondary/ghost/inline** actions.

Example secondary primitive with token-driven variants:

```tsx
// shared/ui/Button.tsx  (secondary/ghost; primary action is Button3D — see doc 25)
import { cva, type VariantProps } from "class-variance-authority";
import { clsx } from "clsx";

const button = cva(
  "inline-flex items-center justify-center gap-2 rounded-md font-medium " +
  "transition-colors duration-[var(--dur-fast)] focus-visible:outline-2 " +
  "focus-visible:outline-brand disabled:opacity-50 disabled:pointer-events-none",
  {
    variants: {
      variant: {
        primary: "bg-brand text-[var(--color-brand-contrast)] hover:opacity-90",
        ghost:   "bg-transparent text-text hover:bg-surface-2",
        danger:  "bg-error text-white hover:opacity-90",
      },
      size: { sm: "h-9 px-3 text-sm", md: "h-11 px-4", lg: "h-14 px-6 text-lg w-full" },
    },
    defaultVariants: { variant: "primary", size: "md" },
  },
);

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>, VariantProps<typeof button> {
  loading?: boolean;
}

export function Button({ variant, size, loading, className, children, ...rest }: ButtonProps) {
  return (
    <button className={clsx(button({ variant, size }), className)} aria-busy={loading} {...rest}>
      {loading && <Spinner size="sm" />}
      {children}
    </button>
  );
}
```

`FuriganaText` — the typographic heart:

```tsx
// shared/ui/FuriganaText.tsx
import type { ReaderToken } from "@/shared/api/types";

export function FuriganaText({ tokens, mode }: { tokens: ReaderToken[]; mode: "off"|"all"|"smart" }) {
  return (
    <span lang="ja" className="jp">
      {tokens.map((t, i) =>
        t.reading && mode !== "off" ? (
          <ruby key={i}>
            {t.surface}
            <rt data-known={mode === "smart" ? String(!t.show_ruby) : "false"}>{t.reading}</rt>
          </ruby>
        ) : (
          <span key={i}>{t.surface}</span>
        ),
      )}
    </span>
  );
}
```

---

## 5. Layout & responsive rules — **mobile-first, centered on desktop**

NihonJung is a **phone-first PWA**. We design every screen for a phone, then on larger
screens we **center the app in a fixed max-width column** rather than spreading content edge
to edge — it keeps the thumb-zone ergonomics and the "app" feel on a laptop.

```mermaid
flowchart LR
    subgraph mobile[Mobile - primary target, full width]
        m1[Top bar: streak · genki · lang]
        m2[Center: task content]
        m3[Bottom: 3D action bar - thumb zone]
        m4[Bottom tab bar]
    end
    subgraph desktop[Desktop - centered app column]
        gutter1[gutter]
        col["max-w-[480px] app column<br/>same mobile UI, centered<br/>tab bar stays inside the column"]
        gutter2[gutter]
    end
```

```tsx
// app/layout/AppShell.tsx — one shell, mobile-first, centered on desktop
export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="min-h-dvh bg-[var(--color-bg-app)] flex justify-center">
      {/*
        The app lives in a phone-width column, centered with gutters on desktop.
        - mobile: column == full viewport width
        - >= sm:  capped at ~480px, a soft "device" frame (subtle border + shadow on desktop)
      */}
      <div className="relative w-full max-w-[480px] bg-surface
                      sm:my-4 sm:rounded-[var(--radius-xl)] sm:shadow-card sm:overflow-hidden
                      min-h-dvh sm:min-h-[calc(100dvh-2rem)]
                      flex flex-col">
        <TopBar />
        <main className="flex-1 overflow-y-auto px-4 pb-[calc(env(safe-area-inset-bottom)+72px)]">
          {children}
        </main>
        <TabBar />   {/* fixed within the column, not the viewport */}
      </div>
    </div>
  );
}
```

**Rules:**
- **One UI, not two.** We do **not** build a separate desktop layout — the same mobile UI is
  centered. (A future wide-desktop enhancement could add a left rail, but MVP centers the
  phone column for simplicity + consistency.)
- **Column width:** `max-w-[480px]` (token `--app-max-width`); content padding `px-4`.
- **Bottom bar lives inside the column** (absolute/sticky to the column, not `position:fixed`
  to the viewport) so on desktop it doesn't float at screen edges.
- **`min-h-dvh`** (dynamic viewport) so mobile browser chrome doesn't clip the bottom bar;
  desktop shows the column with a soft frame (`sm:` border-radius + shadow).
- **Breakpoints:** design at base (mobile) first; the only real breakpoint is `sm` (≥640px) =
  "show the centered device frame".
- **Safe areas:** `env(safe-area-inset-*)` padding on the bottom bar for installed PWAs.
- **Bilingual length:** labels wrap to two lines max; truncate file names with a tooltip;
  never fix widths that clip Indonesian.

```css
/* token */
@theme { --app-max-width: 480px; --color-bg-app: 240 240 240; } /* gutters behind the column */
```

> The wireframes in [`26-wireframes-and-ux-flows.md`](26-wireframes-and-ux-flows.md) are drawn
> at this phone-column width; on desktop imagine them centered with grey gutters.

---

## 6. Iconography, motion, a11y

- **Icons:** one set (e.g. Lucide); decorative icons `aria-hidden`, actionable ones get a
  label.
- **Motion:** `--dur-*` + `--ease-out`; all transitions disabled under
  `prefers-reduced-motion` (already global in §2).
- **Contrast:** semantic colors meet WCAG AA on their surfaces (verify with a token
  contrast test in [`09-frontend-testing.md`](23-testing.md)).
- **Focus:** visible `outline-brand` on every interactive element; logical tab order;
  `MicButton` announces state changes via `aria-live`.

---

## 7. Theming & quota/SRS color semantics

| UI signal | Token |
|-----------|-------|
| Rating Again/Hard/Good/Easy | `rate-again/hard/good/easy` |
| Quota healthy / low / exhausted | `success` / `warning` / `error` (drives `ProgressRing` + banner) |
| Source status pending/ready/failed | `info` / `success` / `error` badge |
| Grounded vs fallback answer | grounded = normal; fallback = `warning` left-border note |

> Next: [`03-state-and-api-client.md`](05-api-client-and-types.md).

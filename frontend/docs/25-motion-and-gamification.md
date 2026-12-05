# frontend/25 — Motion & Gamification

> The "fancy UI" layer: a playful, tactile, **rewarding** feel inspired by Duolingo, but
> with a Japanese identity and a study-tool's restraint. Covers the animation stack, the
> signature **3D pressable button**, a micro-interaction catalog, the **gamification system**
> (streak · XP · 級/段 ranks · kanji crowns · genki energy), the mascot, and — non-negotiable —
> **reduced-motion + 60fps performance**. Pairs with [`03-design-system.md`](03-design-system.md).

> **Design direction (decision):** even though NihonJung is personal + a few testers, we want
> it to feel *delightful and motivating* — momentum matters more than minimalism for daily
> habit. We borrow Duolingo's tactile/gamified language (chunky buttons, springy feedback,
> streaks, celebration) but theme it Japanese (kyū/dan ranks, kanji "petals", a Shiba guide)
> and keep it tasteful + accessible. Recorded as a frontend ADR in
> [`01-architecture-and-decisions.md`](01-architecture-and-decisions.md).

---

## 1. Animation stack (researched, 2026)

| Need | Library | Why |
|------|---------|-----|
| Component motion: springs, gestures, layout, page transitions | **Motion** (`motion`, ex-Framer Motion) | 2026 de-facto standard; declarative, layout animations, gesture + `whileTap`/`whileHover`; covers ~90% of needs |
| Physics-y bespoke motion (mascot bob, jelly) | **@react-spring/web** (optional) | imperative spring physics when Motion's springs aren't enough |
| Designer-authored character animation (mascot, celebrations) | **lottie-react** | play After-Effects/Lottie JSON; lazy-loaded |
| Celebration bursts (level-up, streak, lesson complete) | **canvas-confetti** | tiny, GPU canvas, fire-and-forget |
| Pure-CSS tactile press (the 3D button) | **CSS only** | no JS cost on the most-used interaction |

> Sources informing this: Motion is the most-used React animation lib in 2026
> ([motion.dev](https://motion.dev/), [LogRocket 2026 roundup](https://blog.logrocket.com/best-react-animation-libraries/));
> the 3D button is the box-shadow + `translateY` technique
> ([Medium: replicating Duolingo's button](https://medium.com/@lilskyjuicebytes/clone-the-ui-1-replicating-duolingos-button-in-pure-css-bd37a97edb7e)).

**Bundle discipline:** Motion is imported per-component; Lottie + confetti are **lazy-loaded**
only when a celebration/mascot is shown (never in the critical path). Budget in
[`24-accessibility-and-performance.md`](24-accessibility-and-performance.md).

---

## 2. Motion tokens (spring presets + easings)

Single source of truth so every animation feels like one product:

```ts
// shared/motion/tokens.ts
export const spring = {
  // tactile, slightly overshooting "pop" — the house feel
  pop:    { type: "spring", stiffness: 500, damping: 28, mass: 0.8 },
  // gentle settle for layout/list
  settle: { type: "spring", stiffness: 280, damping: 30 },
  // big celebratory bounce (level-up, correct)
  bounce: { type: "spring", stiffness: 420, damping: 12, mass: 1 },
  // snappy press
  press:  { type: "spring", stiffness: 800, damping: 35 },
} as const;

export const ease = {
  out: [0.16, 1, 0.3, 1] as const,    // emphasized decel
  inOut: [0.65, 0, 0.35, 1] as const,
};

export const duration = { fast: 0.12, base: 0.2, slow: 0.4 };
```

```tsx
// shared/motion/MotionConfig.tsx — global reduced-motion gate
import { MotionConfig } from "motion/react";
export function AppMotion({ children }: { children: React.ReactNode }) {
  // "user" makes Motion respect prefers-reduced-motion: transforms still settle instantly,
  // springs/celebrations are reduced to opacity or skipped.
  return <MotionConfig reducedMotion="user">{children}</MotionConfig>;
}
```

---

## 3. The signature 3D button (pure CSS, tactile)

The most-used control. A solid "base" sits under the face; pressing pushes the face down onto
the base — Duolingo's exact trick, no layout shift, GPU-cheap.

```css
/* shared/ui/Button3D.css — uses design-system color tokens */
.btn3d {
  --face: var(--color-owl);          /* primary = go/correct green */
  --edge: var(--color-owl-edge);     /* a darker shade, the 3D side */
  position: relative;
  border: none;
  border-radius: var(--radius-xl);   /* chunky */
  background: rgb(var(--face));
  color: rgb(var(--color-snow));
  font-weight: 800; letter-spacing: 0.02em; text-transform: uppercase;
  padding: 0.9rem 1.25rem;
  box-shadow: 0 4px 0 rgb(var(--edge));         /* the 3D base */
  transition: transform var(--dur-fast) ease, box-shadow var(--dur-fast) ease, filter .1s;
  touch-action: manipulation;
}
.btn3d:hover  { filter: brightness(1.04); }
.btn3d:active { transform: translateY(4px); box-shadow: 0 0 0 rgb(var(--edge)); }  /* press */
.btn3d:disabled { filter: saturate(.4) brightness(1.1); box-shadow: 0 4px 0 rgb(var(--color-swan)); }
.btn3d:focus-visible { outline: 3px solid rgb(var(--color-sky)); outline-offset: 3px; }

/* variant edges */
.btn3d--blue   { --face: var(--color-sky);     --edge: var(--color-sky-edge); }
.btn3d--coral  { --face: var(--color-coral);   --edge: var(--color-coral-edge); }
.btn3d--ghost  { --face: var(--color-snow);    --edge: var(--color-swan); color: rgb(var(--color-eel)); }

@media (prefers-reduced-motion: reduce) { .btn3d, .btn3d:active { transition: none; } }
```

```tsx
// shared/ui/Button3D.tsx
import { clsx } from "clsx";
export function Button3D({ variant = "owl", className, ...p }:
  React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "owl"|"blue"|"coral"|"ghost" }) {
  return <button {...p} className={clsx("btn3d", variant !== "owl" && `btn3d--${variant}`, className)} />;
}
```

This **replaces** the flat `Button` from the design system as the primary action; the flat
`ghost` stays for tertiary actions.

---

## 4. Micro-interaction catalog

| Interaction | Where | Spec |
|-------------|-------|------|
| **Button press** | everywhere | the 3D CSS press (§3) |
| **Card flip** | Kanji review front→back | `rotateY` 0→180, `spring.settle`, backface-hidden |
| **Correct** | review/drill/spoken | green flash + `spring.bounce` scale 1→1.06→1 + ✓ pop + soft chime + confetti on streaks |
| **Incorrect** | review/drill | horizontal **shake** (`x: [-8,8,-6,6,0]`) + coral border, never harsh |
| **XP gain** | after any correct | "+10 XP" chip floats up & fades; XP bar fills with `spring.settle` |
| **Streak flame** | header, daily complete | flame Lottie scales + ember confetti at milestones (7/30/100) |
| **Level / 級 up** | rank threshold | full-screen takeover: mascot cheer + confetti + new-rank stamp `spring.bounce` |
| **Daily goal ring** | dashboard/header | SVG ring `stroke-dashoffset` animates to % with `ease.out` |
| **Mic pulse** | speaking/translator | concentric pulse rings while listening (reduced-motion: static dot) |
| **Page transition** | route change | shared-layout fade+rise 8px, `duration.base` |
| **List stagger** | due queue, sources | children stagger 0.04s, `spring.settle` |
| **Tab bounce** | bottom nav active | active icon `spring.pop` scale 1.15 |
| **Toast** | feedback | slide+spring in from top, auto-dismiss |

Example — the correct/incorrect feedback (reused by Kanji, drills, spoken-reading):

```tsx
// shared/motion/Feedback.tsx
import { motion } from "motion/react";
import { spring } from "@/shared/motion/tokens";

export function AnswerFeedback({ state, children }: { state: "idle"|"correct"|"wrong"; children: React.ReactNode }) {
  return (
    <motion.div
      animate={
        state === "correct" ? { scale: [1, 1.06, 1] } :
        state === "wrong"   ? { x: [-8, 8, -6, 6, 0] } : {}
      }
      transition={state === "correct" ? spring.bounce : { duration: 0.32 }}
      className={state === "correct" ? "ring-2 ring-owl" : state === "wrong" ? "ring-2 ring-coral" : ""}
    >
      {children}
    </motion.div>
  );
}
```

Celebration (lazy confetti, reduced-motion aware):

```tsx
// shared/motion/celebrate.ts
export async function celebrate(intensity: "small"|"big" = "small") {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;   // respect users
  const confetti = (await import("canvas-confetti")).default;           // lazy
  const count = intensity === "big" ? 160 : 60;
  confetti({ particleCount: count, spread: intensity === "big" ? 100 : 60, origin: { y: 0.7 },
             colors: ["#58cc02", "#1cb0f6", "#ffc800", "#ff5a5f"] });
}
```

---

## 5. Gamification system (themed Japanese, tied to real mechanics)

We gamify the app's **actual** signals — not vanity metrics — so the game *is* the study.

```mermaid
flowchart LR
    rev[Reviews + sessions + drills] --> xp[XP]
    xp --> rank[級 to 段 ranks]
    days[Consecutive study days] --> streak[Streak flame]
    fsrs[FSRS stability per kanji] --> crown[Kanji petals/crowns]
    quota[Audio/token quota remaining] --> genki[Genki energy meter]
    xp & streak & crown --> dash[Dashboard + celebrations]
```

| Mechanic | Backed by | UI |
|----------|-----------|-----|
| **XP** | each correct review / completed session / graded drill grants XP | floating "+XP"; **Overview grid** on profile (`⚡ N XP` cell, bee token); daily-goal ring (planned) |
| **級→段 ranks** (kyū→dan) | cumulative XP / kanji known thresholds | belt-style rank badge; level-up takeover; culturally apt (martial-arts kyū→dan flavor — **not** a JLPT level) |
| **Streak** 🔥 | consecutive **local** days with ≥1 qualifying activity — kanji/grammar review **or** speaking/tutor/translator session (translator counts even with no XP); server `review_logs ∪ sessions`. Full rules: [`backend/docs/33`](../../backend/docs/33-streak-and-activity.md) | header flame + count; freeze grace 1 day; milestone confetti |
| **Kanji crowns / 花 petals** | FSRS `stability` tiers per kanji (new→learning→young→mature→burned) | a 5-petal sakura that fills as a kanji matures |
| **Genki energy** 元気 | the **quota** (audio/token remaining today) reframed as an energy meter | friendly bar that drains with use, refills daily — turns cost-control into a game beat |
| **Daily goal** | a target XP/min set by user | Apple/Duo-style ring; gentle nudge, never punishing |

```ts
// entities/gamification/rank.ts — XP → 級/段 (derived client-side from /dashboard data)
const KYU = [0, 50, 120, 220, 360, 560, 840, 1200, 1700, 2400];      // 10級…1級
export function rankFor(xpTotal: number): { label: string; pct: number } {
  // …map xp to 10級→1級 then 初段→…; returns localized label + progress to next
}
```

> **Tone guardrail:** rewards encourage, never shame. No "you lost your streak!" guilt loops;
> a missed day shows a soft "let's restart 🔥". Genki/quota framing keeps the cost-control honest
> *and* kind. All copy via i18n ([`11-i18n.md`](11-i18n.md)).

Gamification state comes from `GET /dashboard` (extended with `xp`, `streak`, `rank`,
`daily_goal`) and per-card FSRS state already on the client. No new authoritative client state.

---

## 6. The mascot — "Jun" the Shiba 🐕

A friendly guide character (Lottie) gives the app a face and emotional continuity — Duolingo's
single biggest engagement lever, themed for us.

- **Who:** **Jun**, a cheerful Shiba Inu (ニホン**ジュン**). Optional crane/tanuki alternates noted
  for later. A small set of Lottie states: `idle` (breathing bob), `cheer` (correct/level-up),
  `think` (loading/RAG), `wave` (empty states / onboarding), `sleep` (offline).
- **Where:** dashboard hero, lesson-complete screen, empty states, level-up takeover, and a tiny
  corner peek during long voice sessions.
- **Tech:** `lottie-react`, JSON lazy-loaded; a static SVG fallback for reduced-motion / slow
  nets. Never blocks interaction.

```tsx
// shared/ui/Mascot.tsx
import { lazy, Suspense } from "react";
const Lottie = lazy(() => import("lottie-react"));
const SOURCES = { idle: "/mascot/jun-idle.json", cheer: "/mascot/jun-cheer.json", think: "/mascot/jun-think.json" };
export function Mascot({ state = "idle", size = 120 }: { state?: keyof typeof SOURCES; size?: number }) {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches)
    return <img src="/mascot/jun-static.svg" width={size} height={size} alt="" />;
  return <Suspense fallback={<div style={{ width: size, height: size }} />}>
    <LottieFor src={SOURCES[state]} size={size} />
  </Suspense>;
}
```

---

## 7. Accessibility & performance (non-negotiable)

- **`prefers-reduced-motion`** is honored globally (`MotionConfig reducedMotion="user"`, §2) and
  per-effect (confetti/mascot bail to static). Motion conveys *delight*, never *information* —
  every state also has a non-animated signal (color, icon, text).
- **Transforms/opacity only** for anything animated (no animating `width`/`top` → no layout
  thrash); 60fps target on a mid phone ([`24`](24-accessibility-and-performance.md)).
- **Lazy everything heavy:** Lottie JSON + confetti load on demand; the 3D button is pure CSS.
- **No motion sickness:** parallax/large translations avoided; celebrations are brief (<1.2s).
- **Focus + ARIA** unaffected by motion; `aria-live` announces XP/level changes for SR users.
- **Battery/CPU:** mascot idle loops pause when offscreen (IntersectionObserver) and during
  active voice/translator sessions.

---

## 8. Feature wiring

| Feature | Fancy bits |
|---------|-----------|
| Kanji SRS ([`14`](14-feature-kanji-srs.md)) | card flip, correct/wrong feedback, XP, crowns/petals, streak, confetti on deck clear, Jun cheer |
| AI Tutor ([`35`](35-feature-ai-tutor-realtime.md)) | mic pulse, live caption rise, session-complete celebration + XP |
| Translator ([`13`](13-feature-translator.md)) | mic pulse, caption spring-in (utility tone — lighter, no XP) |
| Lesson player ([`32`](32-feature-lesson-player.md)) | answer feedback, streak of correct, XP |
| Dashboard ([`18`](18-feature-dashboard.md)) | daily ring, streak flame, rank badge, Jun hero, animated stats |

## 9. Open questions / to verify
- Commission/realize the Jun Lottie set vs. start with a static SVG mascot for MVP.
- Exact XP/rank thresholds + daily-goal defaults (tune so daily study feels achievable).
- Whether `/dashboard` gains `xp/streak/rank` server-side (preferred, authoritative) or the
  client derives from existing counters — coordinate with
  [`backend/docs/15-rest-library-admin-dashboard.md`](../../backend/docs/15-rest-library-admin-dashboard.md).
- Sound design (subtle chimes) on/off default — likely off by default, opt-in.

> Tokens + base components: [`03-design-system.md`](03-design-system.md). Next feature UIs:
> [`35-feature-ai-tutor-realtime.md`](35-feature-ai-tutor-realtime.md), [`14-feature-kanji-srs.md`](14-feature-kanji-srs.md).

# frontend/24 — Accessibility & Performance

> The guarantees that keep the **fancy, animated** UI usable and fast: WCAG-AA accessibility,
> `prefers-reduced-motion` parity, and Core Web Vitals / bundle budgets on a mid-range phone.
> These are **gates**, not aspirations — the playful layer ([`25-motion-and-gamification.md`](25-motion-and-gamification.md))
> ships *only* because it meets them.

---

## 1. Accessibility checklist (WCAG 2.1 AA)

| Area | Rule |
|------|------|
| **Reduced motion** | `MotionConfig reducedMotion="user"`; confetti/Lottie bail to static; flip→fade. Motion is **never** the only signal — every state also has color/icon/text. |
| **Contrast** | text + UI ≥ AA on its surface; the vibrant palette is checked by a token-contrast test (below). |
| **Focus** | visible `outline-brand` on every interactive element; logical tab order; focus trapped in sheets/modals; restored on close. |
| **Keyboard** | all actions keyboard-reachable (3D buttons are `<button>`; rating, mic, tabs operable without a pointer). |
| **ARIA / SR** | `aria-label` on icon buttons; `aria-live="polite"` for XP/level/streak + translator captions + mic state; `aria-pressed` on the mic. |
| **Japanese** | JP runs use `lang="ja"`; furigana `<ruby>`/`<rt>` are decorative (`user-select:none`), real reading also available on define. |
| **Targets** | min 44×44px hit areas (dense JP text gets padded tap zones). |
| **Forms** | labels tied to inputs; errors announced; no color-only error signal. |
| **Media** | mic permission prompts clearly; no autoplay audio without a user gesture. |

```ts
// tests/a11y/contrast.test.ts — every semantic pair meets AA
for (const [fg, bg] of SEMANTIC_PAIRS) expect(contrastRatio(fg, bg)).toBeGreaterThanOrEqual(4.5);
```

```tsx
// axe smoke on key screens (tests/a11y/axe.smoke.test.tsx)
test("dashboard has no axe violations", async () => {
  const { container } = render(<DashboardPage />, { wrapper: Providers });
  expect(await axe(container)).toHaveNoViolations();
});
```

---

## 2. Reduced-motion parity (the deal with "fancy")

```mermaid
flowchart LR
    A[prefers-reduced-motion: reduce] --> B[springs → instant]
    A --> C[confetti/Lottie → skipped/static]
    A --> D[card flip → cross-fade]
    A --> E[count-ups/rings → final value]
    B & C & D & E --> F[same info, no vestibular load]
```

Every animation in [`25`](25-motion-and-gamification.md) has a documented reduced-motion
fallback; a test (`a11y.reducedmotion.test`) renders key flows with reduced motion forced and
asserts content parity + no confetti/Lottie mount.

---

## 3. Performance budgets (mid phone, 4G)

| Metric | Target |
|--------|--------|
| LCP | < 2.5s |
| INP (interaction) | < 200ms |
| CLS | < 0.1 (3D button uses transform, no layout shift) |
| TTI (cold) | < 3s |
| Initial JS (gz) | ≤ 230 KB ([`20`](20-environment-and-build.md)) |
| Animation frame rate | 60fps (transforms/opacity only; no animating layout props) |

```mermaid
flowchart LR
    precache[SW precaches shell] --> fast[instant repeat launch]
    split[route + heavy-lib code-split] --> small[small entry]
    transforms[animate transform/opacity only] --> smooth[60fps]
    lazy[Lottie/confetti/furigana lazy] --> light[critical path light]
```

---

## 4. Performance techniques (already specced, enforced here)
- **Precache app shell** (Workbox, [`09`](09-pwa-and-service-worker.md)) → instant launch + offline.
- **Code-split** per route + lazy heavy libs ([`20`](20-environment-and-build.md)).
- **Transforms/opacity-only** animations; `will-change` used sparingly; 3D button is pure CSS.
- **Pause offscreen** Lottie (IntersectionObserver) + during voice/translator sessions
  ([`25`](25-motion-and-gamification.md) §7).
- **React Query** dedupes/caches; no waterfall fetches; prefetch primary tabs on idle.
- **Virtualize** long lists (due queue, sources) if they grow.

---

## 5. CI gates
- **Lighthouse CI** (perf + a11y + PWA) on the preview build; budgets in §3 — warn first,
  block once baselined ([`22`](22-deployment-cloudbuild-ci.md), [`23`](23-testing.md)).
- **axe** smoke + **contrast** test on every push.
- **Bundle-size** check fails the build over budget.

## 6. Acceptance criteria (cross-cutting X-1, X-2, a11y)
| AC | Test |
|----|------|
| Installs + offline review works | `pwa.install.spec`, `offline.review.spec` |
| Reduced-motion: full parity | `a11y.reducedmotion.test` |
| No axe violations on key screens | `axe.smoke.test` |
| Contrast meets AA | `contrast.test` |
| Meets bundle + Web Vitals budgets | Lighthouse CI |

## 7. Open questions / to verify
- Lighthouse thresholds to gate (vs warn) once we have a baseline.
- Real-device testing matrix (a couple of mid Android + iOS Safari).

> Motion spec these gates govern: [`25-motion-and-gamification.md`](25-motion-and-gamification.md).
> Testing harness: [`23-testing.md`](23-testing.md).

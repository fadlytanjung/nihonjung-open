# frontend/30 — Kanji session delivery (FE view) + skeleton loading

> **Status: design.** The PWA side of the kanji "card-game" rework. The API contract is
> **unchanged** — `/srs/due/personalized?limit=15` still returns a `DueOut`; only the *server-side
> selection* changes (backend [`36`](../../backend/docs/36-kanji-card-delivery-and-scheduling.md)).
> So most of the FE work is **none** — plus one requested UX change: replace the sakura/spinner
> deck loader with a **skeleton card**. Builds on [`14`](14-feature-kanji-srs.md) /
> [`27`](27-feature-kanji-rich-review.md).

---

## 1. What changes for the FE (mostly nothing)

The review flow (`useReviewSession`, `KanjiReviewPage`, `KanjiCard`, `RatingBar`) is untouched: it
still fetches a frozen 15-card session, shows cards, posts `/srs/review`. The behavior the user
*feels* improves purely because the server now:

- deals from the **whole 262-kanji deck** (coverage-first), not a frozen 15–50,
- never re-deals a card the same day (no intraday churn),

so consecutive sessions show **new / longest-unseen** kanji instead of the same handful. No client
logic implements this — don't reintroduce client-side shuffling or dedup; the server's frozen
`study_sessions` set is authoritative (it already survives reload, doc 32).

Optional polish (not required): show "new" vs "review" affordance per card if the `DueItem`
exposes it, and a small "X new today" hint — both read-only from the existing payload.

---

## 2. Replace the sakura loader with a skeleton card (requested)

**Remove:** [`KanjiLoader.tsx`](../src/features/kanji/components/KanjiLoader.tsx) — the spinning
conic-gradient genki ring + pulsing 桜 + drifting petals shown while the deck loads
(`KanjiReviewPage` line ~30). The owner wants it gone.

**Replace with:** a **skeleton of the actual kanji card** — same frame, size, radius, and shadow as
[`KanjiCard`](../src/features/kanji/components/KanjiCard.tsx) / `CardFaces`, with shimmer
placeholders where the real content sits:

- a large rounded block where the **glyph** renders (center),
- 2–3 short lines where the **reading/meaning** lines sit,
- a row of pill blocks where the **RatingBar** buttons sit.

So the loading state is the *same card silhouette* the user is about to see — it just shimmers,
then swaps to the real card with no layout shift.

### 2.1 Implementation sketch
- New `KanjiCardSkeleton.tsx` next to `KanjiCard.tsx`, reusing the card's container classes (extract
  the frame classes into a shared `cardFrame` const or a tiny `CardShell` wrapper so the skeleton
  and the real card can't drift apart).
- Shimmer = a Tailwind `animate-pulse` (or a reduced-motion-safe gradient sweep) over
  `bg-surface-2` blocks. **Honor `prefers-reduced-motion`** (global `MotionConfig reducedMotion`)
  — under reduced motion, show static muted blocks, no sweep (a11y rule, `24`).
- `KanjiReviewPage`: swap `return <KanjiLoader … />` for `return <KanjiCardSkeleton />`.
- Keep the existing `KanjiStudyModal` / `SavingOverlay` effects (the ask is specifically the deck
  loader). Delete `KanjiLoader.tsx` once nothing imports it, and drop the now-unused
  `kanji.loading` label if it's only the spinner's.

### 2.2 Why skeleton over spinner
A skeleton in the card's shape sets the right expectation (a card is coming), avoids the
"flashy spinner → content jump" reflow, and matches modern loading UX. It's cheaper than the
animated ring and reads as faster.

---

## 3. Acceptance criteria
- Deck load shows a **card-shaped skeleton** (same frame as the real card), shimmering, swapping to
  the first real card with **no layout shift**; the sakura/spinning-gradient loader is gone.
- Reduced-motion users see a static skeleton (no sweep).
- Review flow, rating, session-end, and streak popup are unchanged.
- Consecutive sessions surface fresh/longest-unseen kanji (delivered by backend `36`).

---

> See also: backend delivery/scheduling
> [`backend/docs/36`](../../backend/docs/36-kanji-card-delivery-and-scheduling.md) · kanji rich
> review [`27`](27-feature-kanji-rich-review.md) · a11y/perf [`24`](24-accessibility-and-performance.md)
> · motion [`25`](25-motion-and-gamification.md).

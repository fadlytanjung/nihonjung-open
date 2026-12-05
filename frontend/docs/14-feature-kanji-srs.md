# frontend/14 — Feature: Kanji SRS Deck

> The daily review loop (F3/F4/F5): a deck of due Kanji cards with a **flip**, color-coded
> **rating**, **mnemonics**, the **spoken-reading drill**, and the full gamification payoff
> (XP, mastery **petals 🌸**, streak, deck-clear confetti + Jun cheer). Optimistic + offline
> via [`10-offline-sync-indexeddb.md`](10-offline-sync-indexeddb.md); server-authoritative
> FSRS ([`backend/docs/24-srs-fsrs-service.md`](../../backend/docs/24-srs-fsrs-service.md)).
> Wireframe: [`26-wireframes-and-ux-flows.md`](26-wireframes-and-ux-flows.md) §5.

> **Phase 2 (rich review):** active recall (type/voice before reveal), audio, LLM explain,
> stroke animation — specified in [`27-feature-kanji-rich-review.md`](27-feature-kanji-rich-review.md).
> The MVP built first uses flip → rate; phase 2 replaces the front face with recall-first UX.

---

## 1. Screen (low-fi)

```text
   FRONT                          BACK (flip)
┌──────────────────────────┐   ┌──────────────────────────┐
│ ✕     ▓▓▓▓▓░░░  12/24     │   │ ✕     ▓▓▓▓▓░░░  12/24     │
│   reading + meaning?      │   │      論  →  ろん          │
│      ┌────────┐           │   │  on ロン · kun —          │
│      │   論   │           │   │  meaning teori / theory   │
│      └────────┘           │   │  🧠 言+侖 → ordering words │
│     🌸🌸🌸○○ mastery       │   │  例 論文(ろんぶん)         │
│   ╔══════════════════╗   │   │ Again Hard Good Easy      │
│   ║   Show answer    ║   │   │ ╔🟥╗ ╔🟧╗ ╔🟩╗ ╔🟦╗       │
│   ╚══════════════════╝   │   │  <1m  8m   4d   9d         │
│   🎤 …or say the reading  │   └──────────────────────────┘
└──────────────────────────┘
```

---

## 2. Slice

```
features/kanji/
├── index.ts
├── ReviewPage.tsx              # owns the queue + session state
├── components/
│   ├── KanjiCard.tsx           # flip container (front/back)
│   ├── CardFront.tsx  CardBack.tsx
│   ├── RatingBar.tsx           # 4 color 3D buttons + next-interval hints
│   ├── MasteryPetals.tsx       # 🌸 fills with FSRS stability tier
│   ├── SpokenReadingDrill.tsx  # mic mode (reuses shared WS + mic)
│   └── DeckCompleteSheet.tsx   # confetti + Jun + XP summary
├── hooks/
│   ├── useReviewSession.ts     # queue, advance, optimistic review, XP
│   └── useSpokenReading.ts     # mic → /srs/review mode=spoken
└── model/types.ts              # KanjiCardVM, MasteryTier
```

---

## 3. Review session hook

```ts
// features/kanji/hooks/useReviewSession.ts
import { useState, useCallback } from "react";
import { useDueCards } from "@/entities/card/useDueCards";
import { useReviewMutation } from "./useReviewMutation";   // optimistic + offline queue (doc 04/10)
import { celebrate } from "@/shared/motion/celebrate";
import { useUi } from "@/shared/ui/uiStore";

export function useReviewSession(deck?: string) {
  const { data: cards = [] } = useDueCards(deck);
  const review = useReviewMutation(deck);
  const [i, setI] = useState(0);
  const [flipped, setFlipped] = useState(false);
  const [feedback, setFeedback] = useState<"idle"|"correct"|"wrong">("idle");
  const pushToast = useUi((s) => s.pushToast);
  const current = cards[i];

  const rate = useCallback(async (rating: 1|2|3|4) => {
    setFeedback(rating >= 3 ? "correct" : "wrong");
    await review.mutateAsync({ cardId: current.id, rating, reviewedAt: new Date().toISOString(),
                               mode: "recognition" });
    const gained = xpFor(rating);
    pushToast({ kind: "success", msg: `+${gained} XP` });   // floats up
    setTimeout(() => {
      setFeedback("idle"); setFlipped(false);
      if (i + 1 >= cards.length) finishDeck();
      else setI(i + 1);
    }, rating >= 3 ? 420 : 650);                              // let the bounce/shake play
  }, [current, i, cards.length, review]);

  const finishDeck = useCallback(() => {
    celebrate("big");                                        // 🎉 (reduced-motion safe)
    // DeckCompleteSheet shows XP earned, new streak, any 級-up
  }, []);

  return { current, index: i, total: cards.length, flipped, feedback,
           flip: () => setFlipped(true), rate, done: i >= cards.length };
}
```

- **Optimistic + offline:** `useReviewMutation` enqueues to IndexedDB and advances FSRS with
  `ts-fsrs` locally; the server reconciles on sync (ADR-005). The user never waits on the
  network mid-review.
- **XP** is client-derived for the float animation; the authoritative total comes from
  `/dashboard`.

---

## 4. The flip card (Motion)

```tsx
// features/kanji/components/KanjiCard.tsx
import { motion } from "motion/react";
import { spring } from "@/shared/motion/tokens";

export function KanjiCard({ flipped, front, back }:
  { flipped: boolean; front: React.ReactNode; back: React.ReactNode }) {
  return (
    <div className="relative [perspective:1200px]">
      <motion.div
        className="relative [transform-style:preserve-3d]"
        animate={{ rotateY: flipped ? 180 : 0 }}
        transition={spring.settle}
      >
        <div className="[backface-visibility:hidden]">{front}</div>
        <div className="absolute inset-0 [transform:rotateY(180deg)] [backface-visibility:hidden]">
          {back}
        </div>
      </motion.div>
    </div>
  );
}
```
Reduced-motion: `MotionConfig reducedMotion="user"` turns the flip into an instant
cross-fade (no spin) — content parity preserved ([`25`](25-motion-and-gamification.md) §2,7).

---

## 5. Rating bar (color-coded 3D buttons)

```tsx
// features/kanji/components/RatingBar.tsx
import { Button3D } from "@/shared/ui/Button3D";
const RATINGS = [
  { r: 1, key: "again", variant: "coral" as const },
  { r: 2, key: "hard",  variant: "fox" as const },
  { r: 3, key: "good",  variant: "owl" as const },
  { r: 4, key: "easy",  variant: "blue" as const },
];
export function RatingBar({ intervals, onRate }:
  { intervals: Record<number,string>; onRate: (r:1|2|3|4)=>void }) {
  const { t } = useTranslation();
  return (
    <div className="grid grid-cols-4 gap-2">
      {RATINGS.map(({ r, key, variant }) => (
        <div key={r} className="flex flex-col items-center gap-1">
          <Button3D variant={variant} className="w-full" onClick={() => onRate(r as 1|2|3|4)}>
            {t(`srs.${key}`)}
          </Button3D>
          <span className="text-xs text-muted">{intervals[r]}</span>  {/* <1m / 8m / 4d / 9d */}
        </div>
      ))}
    </div>
  );
}
```
Next-interval hints come from a local `ts-fsrs` preview so the learner sees the consequence
of each rating before tapping.

---

## 6. Mastery petals 🌸 (FSRS stability → tier)

```tsx
// features/kanji/components/MasteryPetals.tsx — 5 sakura petals fill as a kanji matures
const TIERS = ["new","learning","young","mature","burned"] as const;  // by fsrs.stability bands
export function MasteryPetals({ tier }: { tier: number /*0..5*/ }) {
  return (
    <div aria-label={`mastery ${tier} of 5`} className="flex gap-0.5">
      {Array.from({ length: 5 }, (_, n) => (
        <span key={n} className={n < tier ? "text-pink-400" : "text-swan"}>🌸</span>
      ))}
    </div>
  );
}
```
A petal "pops" (spring) when a review pushes the card into the next stability band — a tiny,
honest progress signal tied to real retention, not vanity.

---

## 7. Spoken-reading drill (F5)

```text
┌──────────────────────────┐
│      論                    │
│  say the reading aloud     │
│      ((  ◉  )) listening    │
│   ╔══════════════════╗    │
│   ║   ●  Speak now   ║    │   3D mic
│   ╚══════════════════╝    │
└──────────────────────────┘
```
`useSpokenReading` opens a short voice turn (reuses [`06-websocket-client.md`](06-websocket-client.md))
→ `POST /srs/review` `mode=spoken` with the heard reading; server checks correctness
([`backend/docs/24`](../../backend/docs/24-srs-fsrs-service.md) §2). Correct → same green
bounce/XP; wrong → reschedule (Again), gentle shake. Counts against the audio quota (⚡).

---

## 8. Feedback states (delight, never shame)

| Event | Visual | Sound (opt-in) |
|-------|--------|----------------|
| Good/Easy | green flash + `spring.bounce`, "+XP" float, petal pop | soft chime |
| Hard | amber tick, smaller pop | — |
| Again / wrong spoken | gentle horizontal shake + coral ring | — |
| Deck cleared | full-screen 🎉 + Jun cheer + XP/streak summary + any 级-up | fanfare |
| Streak milestone (7/30/100) | ember confetti on the 🔥 | — |

All animations honor `prefers-reduced-motion` (color/text fallbacks); copy via i18n.

---

## 9. Offline & sync
Due cards + last-known payloads are cached (IndexedDB); reviews queue and sync on reconnect;
the server's authoritative `fsrs_state`/`next_due` is adopted on `/srs/sync`
([`10-offline-sync-indexeddb.md`](10-offline-sync-indexeddb.md)). A cold offline launch can
still clear the day's deck.

## 10. Acceptance criteria (trace F3/F4/F5, stories 2-1..2-4)
| AC | Test |
|----|------|
| Flip reveals readings/meaning/mnemonic/example | `KanjiCard.test` |
| Rating updates interval + advances; XP floats | `useReviewSession.test` |
| Spoken reading clears/flags a card | `useSpokenReading.test` + e2e |
| Offline reviews persist + reconcile | `offline.review.spec` |
| Reduced-motion: flip→fade, no confetti | `a11y.reducedmotion.test` |

## 11. Open questions / to verify
- Petal stability bands (map `fsrs.stability` → 0..5) — tune with real review data.
- XP-per-rating curve so a session feels rewarding but not inflated.
- Recognition vs production vs spoken mix per session (user setting?) — **resolved in doc 27:**
  default becomes **production (recall-first)**; classic flip mode kept temporarily.

> Related: [`27-feature-kanji-rich-review.md`](27-feature-kanji-rich-review.md) (phase 2),
> [`25-motion-and-gamification.md`](25-motion-and-gamification.md),
> [`35-feature-ai-tutor-realtime.md`](35-feature-ai-tutor-realtime.md) (shared mic), dashboard
> [`18-feature-dashboard.md`](18-feature-dashboard.md).

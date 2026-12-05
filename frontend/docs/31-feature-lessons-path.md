# frontend/31 — Feature: Lessons path

> **Status: partial implementation (2026-06).** Core path live at `/learn` (`LessonsPathPage.tsx`).
> Wireframe fidelity (winding trail, skill icons, chapter-complete modal) is **simplified** in v1 —
> flat vertical chapter cards with part pips. The **learning path** — a vertical trail of
> **Chapter (Bab)** nodes the learner walks through, with progress, skill hints, and a "start" entry.
> Consumes `GET /lessons/path` ([`backend/docs/42`](../../backend/docs/42-lessons-delivery-api.md)).
> In-lesson experience: [`32-feature-lesson-player.md`](32-feature-lesson-player.md).

> **Our design, our concept.** Duolingo's path (`data/ss/IMG_2798`, `Screenshot 2.24.06`) is a
> *concept* reference only. We use **our** Japanese-themed system — Jun mascot, genki ⚡ / streak 🔥 /
> XP / 級 ranks, washi/sakura palette, the 3D button — from [`03-design-system.md`](03-design-system.md)
> + [`25-motion-and-gamification.md`](25-motion-and-gamification.md). One column `max-w-[480px]`
> (ADR-F7); 60fps transform/opacity; `prefers-reduced-motion` honored.

> **NO level/JLPT in the UI** ([[no-jlpt-level-in-ui]]). Nodes are **chapters** ("Bab 2 · Ini apa?"),
> never "N5". Copy is encouraging, level-free.

---

## 1. Screen gallery

### 1.1 Path — the trail (default)
```text
┌────────────────────────────────┐
│  🔥12      ⚡40      級 9級       │  topbar: streak · genki · rank (no gems, no level)
├────────────────────────────────┤
│  ╭────────────────────────────╮ │
│  │ BAB 2 · Ini apa?         📖 │ │  sticky chapter header (📖 → reader, doc 17/40)
│  ╰────────────────────────────╯ │
│              ⬤ ✓                 │  done node
│            ╱                     │
│          ⬤ 字                    │  done node, skill icon (kanji)
│            ╲                     │
│        ╭────────╮                │
│        │  (▶)   │  ← current     │  current node: gently pulses; tap → start popover
│        │  +30XP │                │
│        ╰────────╯                │
│            ╱                     │
│          ◌ 🎧                    │  next (reachable, not started)
│            ╲                     │
│          🔒                      │  locked (later in chapter / next chapter)
│   ── Bab 3 (terkunci) ──         │  next chapter divider (locked)
│  ──────────────────────────     │
│   ╔══════════════════════════╗  │
│   ║   Mulai · Bab 2  +30 XP  ║  │  3D primary → jumps to current node's lesson
│   ╚══════════════════════════╝  │
└────────────────────────────────┘
   [🏠] [🈶] [🗣] [📚] [👤]            bottom tab bar (inside the column)
```

### 1.2 Node tap → start popover (a node is not an instant launch)
```text
        ╭──────────────────────────╮
        │  Bab 2 · Pelajaran        │   tapping the current/next node opens this
        │  字 Kosakata & Kanji      │   (skill, count, XP, best accuracy)
        │  10 soal · +30 XP         │
        │  Terbaik: 88%             │
        │   ╔════════════════════╗  │
        │   ║   MULAI  (3D)      ║  │   → /learn/:chapterId (player, doc 32)
        │   ╚════════════════════╝  │
        ╰──────────────────────────╯
```
- A node tap shows intent + reward **before** launching (avoids accidental starts). The 3D CTA in the
  footer is a shortcut to the current node's popover→start.

### 1.3 Locked node nudge
```text
        ╭──────────────────────────╮
        │  🔒 Belum terbuka         │
        │  Selesaikan pelajaran     │
        │  sebelumnya dulu ya.      │
        │           [ Oke ]         │
        ╰──────────────────────────╯
```

### 1.4 Chapter complete (celebration)
```text
┌────────────────────────────────┐
│            🎊 Jun ber-yatta!     │  lazy confetti + mascot (reduced-motion → static)
│        "Bab 2 selesai!" 🏮       │
│   級 9級 ▰▰▰▰▰  → 8級 terbuka!   │  rank-up moment (martial-arts flavor, not JLPT)
│   +120 XP   🔥 streak aman       │
│   Bab 3 terbuka 🔓               │
│   ╔══════════════════════════╗  │
│   ║   Lanjut ke Bab 3        ║  │
│   ╚══════════════════════════╝  │
└────────────────────────────────┘
```

### 1.5 Empty (no published chapters yet)
```text
┌────────────────────────────────┐
│            📚  (Jun reads)       │
│   "Materi sedang disiapkan."    │
│   Cek lagi nanti ya!            │
└────────────────────────────────┘
```

### 1.6 Offline
```text
┌────────────────────────────────┐
│  (cached path renders, dimmed)  │
│  ⚠ Sambungkan internet untuk    │   CTA disabled; path is read-only
│     belajar.                    │   (lessons need the server to grade — ADR-F4)
└────────────────────────────────┘
```

---

## 2. Node states (from `state` on each chapter/node)

| state | look | interaction |
|-------|------|-------------|
| `done` | washi-green ⬤ ✓ + skill icon | tap → popover "Ulangi" (replay, partial XP) |
| `active` (current) | pulsing ring, raised, `+XP` label | tap → start popover (1.2) |
| `next` | solid but un-pulsed ◌ | tap → start popover if reachable |
| `locked` | grey 🔒 | tap → nudge (1.3), no navigation |

Skill icon per node from its dominant `skill` (vocab/kanji 字/grammar/listening 🎧/speaking 🗣) —
flavor only, **never** a level.

---

## 3. Slice (implemented)

```
features/lessons/
├── LessonsPathPage.tsx          # route /learn — flat chapter cards (not winding trail yet)
│   ├── LessonNode (inline)      # one card: state, parts k/N, tap → sheet
│   ├── StartLessonSheet (inline)# start popover (Sheet)
│   └── PathEmpty (inline)
└── hooks.ts                     # useLessonsPath → GET /lessons/path

entities/lessons/
├── api.ts                       # fetchLessonsPath, startLesson, answer, …
└── types.ts                     # ChapterNode, LessonSessionOut, …
```

> **UI drift vs wireframe:** the spec shows a winding Duolingo-style trail (`PathTrail` /
> `LessonNode` with skill icons). The shipped UI uses a **simpler flat card list** per chapter with
> `parts_total` / `completed_parts` progress — same data contract, less visual polish.

---

## 4. Data + state

```tsx
// features/lessons/hooks.ts
export function useLessonsPath() {
  const lang = useLang();
  return useQuery({ queryKey: lessonsKeys.path(lang), queryFn: () => lessonsApi.path(lang),
                    staleTime: 60_000 });
}
```
- Server authoritative for `state`/`progress`/`xp`/`rank`; the client renders. Start → `/learn/:chapterId`.
- **Three state homes** (ADR-F1): React Query (persisted → instant/offline read), Zustand/component
  (scroll, popover, animations), nothing learning-durable here (attempts live server-side via the
  player).

---

## 5. Motion & gamification
- Current node pulses (spring); completed→current advance plays a one-shot pulse; rank-up and
  chapter-complete reuse the celebration pattern ([`25`](25-motion-and-gamification.md),
  [`29`](29-notification-system.md)). All transform/opacity; reduced-motion → static highlights +
  final values.

---

## 6. Acceptance criteria

| AC | Test |
|----|------|
| Path renders chapters in order with done/active/next/locked states | `useLessonsPath.test`, `PathTrail.test` |
| **No level/JLPT text anywhere** | `copy.no-jlpt` (extends the CI guard) |
| Node tap shows start popover; locked shows nudge; neither auto-launches | `LessonNode.test`, `StartLessonPopover.test` |
| Start / CTA navigates to the player | e2e `lessons.start.spec` |
| Chapter-complete modal shows XP + rank-up + next-chapter unlock | `ChapterCompleteModal.test` |
| Reduced-motion: no pulse/confetti, state still legible | `a11y.reducedmotion.test` |
| Offline shows cached path read-only, CTA disabled | `lessons.offline.spec` |

## 7. Open questions
- ~~Sub-lesson nodes within a chapter vs one node per chapter.~~ **Resolved (v1):** one node per
  chapter showing **segmented part progress** (k/N pips from `completed_parts`/`parts_total`);
  MULAI launches the **current** (first not-done) part. The backend slices a chapter into ordered
  parts of `lesson_part_size` ([`backend/docs/42`](../../backend/docs/42-lessons-delivery-api.md) §3);
  no separate sub-nodes on the trail.
- Where "practice/review" (mixed SRS) nodes sit on the trail (post-personalization).
- Replay XP policy for `done` nodes (reduced/none).

> Next: the player [`32-feature-lesson-player.md`](32-feature-lesson-player.md) · admin content studio
> [`33-admin-content-studio.md`](33-admin-content-studio.md) · backend delivery
> [`42`](../../backend/docs/42-lessons-delivery-api.md) · design system [`03`](03-design-system.md).

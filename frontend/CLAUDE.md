# frontend/CLAUDE.md — NihonJung PWA

React 19 + Vite + TypeScript **PWA** — installable, offline-tolerant, bilingual (ID/EN),
**fancy + gamified**, mobile-first. Implement from [`frontend/docs/`](docs/00-overview.md).
Read root [`/CLAUDE.md`](../CLAUDE.md) first.

## Stack
React 19 · Vite 6 · TS (strict) · Tailwind v4 · React Router 7 · TanStack Query 5 (+ Table 8) ·
Zustand · **Motion** (ex-Framer-Motion) · `lucide-react` · `@dnd-kit` · `hanzi-writer` ·
`wanakana` · `react-hook-form`. i18n is a tiny in-house hook (`shared/i18n`), **not** i18next;
the PWA manifest is hand-rolled in `static/` (no `vite-plugin-pwa`). Tests: Vitest — pure logic
in `*.test.ts` (Node), rendered components in `*.test.tsx` (jsdom + Testing Library); run with
`pnpm test`. MSW and Playwright are spec'd in `23-testing.md` but not set up.

## Architecture (ADR-F1…F8 in `01-architecture-and-decisions.md`)
**Feature-sliced:** `features/* → entities/* → shared/*` (no cross-feature imports).
**State homes (never mixed):** React Query (server) · Zustand (UI). IndexedDB offline
persistence is spec'd (`10-offline-sync-indexeddb.md`) but not implemented yet.

## Key docs
| Topic | Doc |
|-------|-----|
| Structure / routing / bootstrap | `02` · `08` |
| **Design system** (vibrant tokens, 3D button) | `03-design-system.md` |
| State · API client · WS client | `04` · `05` · `06` |
| Auth · PWA/SW · offline-sync · i18n | `07` · `09` · `10` · `11` |
| Feature UIs | **`35` AI Tutor (F1 — next)** · `13` translator · `14` kanji MVP · **`27` kanji rich review** · `18` dashboard · `19` admin |
| **Lessons (exercise bank)** | **`31` lessons path · `32` lesson player · `33` admin content studio** (backend `38`–`42`) |
| **Admin Console (desktop)** | **`34` admin console + web security** (absorbs `19` cost panel; role `learner` ex-`tester`; server-enforced RBAC) |
| Build · hosting · deploy · test · a11y/perf | `20` · `21` · `22` · `23` · `24` |
| **Motion + gamification** | `25-motion-and-gamification.md` |
| **Wireframes (low-fi UX)** | `26-wireframes-and-ux-flows.md` |

## Non-negotiable rules
- **No provider keys client-side** (ADR-004). Talk only to our api per the contract
  (`backend/docs/10-api-contract.md`); wire types are hand-maintained in `entities/*/types.ts`
  and stay `snake_case` end-to-end (current code), so grep the contract before changing them.
- **Server is authoritative** (FSRS, quotas). Client is optimistic + offline-first for *study*
  (SRS review, downloaded reading); speaking/translator/RAG are **online-only** with a clear
  empty state (ADR-F4).
- **Access token in memory only**; refresh in an HttpOnly cookie; silent refresh (`07`, ADR-F3).
- **Mobile-first, one UI centered at `max-w-[480px]` on desktop** (`03` §5, ADR-F7) — no
  separate desktop layout; bottom tab bar lives inside the column.
- **Fancy but accessible** (ADR-F5/F6): the pure-CSS 3D button is the primary action; Motion for
  springs/gestures; Lottie/confetti lazy-loaded. **Everything honors `prefers-reduced-motion`**
  (global `MotionConfig reducedMotion="user"`); WCAG-AA contrast; visible focus; 60fps
  (animate transform/opacity only). See `24` + `25`.
- **NO JLPT level in UI copy.** Position as a "Japanese travel/life companion"; level-free,
  encouraging language. Gamification ranks (級/段) are martial-arts flavor, not JLPT. A CI test
  (`copy.no-jlpt`) enforces this (`11-i18n.md`, `23-testing.md`).
- **Never `fetch` in a component** — use typed hooks over React Query + the api client.

## Run it (local)
```bash
cd frontend
cp .env.example .env                  # VITE_* public config only (no secrets)
pnpm install && pnpm dev              # :5173, expects the api on :8080
pnpm run typecheck && pnpm run build  # the current CI gate (no unit tests yet)
```
CI gate today: `tsc --noEmit` + `vite build` (`.github/workflows/ci.yml`); the full gate
(eslint · vitest · bundle-size · a11y smoke) is spec'd in `22` §6, `23`, `24`.

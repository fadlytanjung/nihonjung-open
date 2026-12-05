# frontend/00 — Frontend Overview & Index

> The PWA: a **React 19 + Vite + TypeScript** app — installable, offline-tolerant, bilingual
> (ID/EN), speaking-first. It holds **no provider keys** (ADR-004) and talks only to our api
> over REST + WebSocket per the contract
> ([`backend/docs/10-api-contract.md`](../../backend/docs/10-api-contract.md)). This folder is the
> frontend **build tier** — code-heavy, implementable specs.

---

## 1. Responsibilities & non-responsibilities

| The PWA does | The PWA never does |
|--------------|--------------------|
| Render UI, route, manage view state | Call Gemini directly |
| Capture mic audio, stream over WS to our api (voice + translator) | Hold any provider/API secret |
| Cache for offline (SRS reviews, downloaded readings) | Compute authoritative FSRS state (server is source of truth) |
| Optimistic SRS review + queue + sync | Enforce quotas (server-side only; UI reflects remaining) |
| i18n (ID/EN), furigana rendering | Persist long-term data of record |

---

## 2. Document index — `frontend/docs/`

> Status: ✅ written · 🟡 drafting · ⬜ planned.

### Foundations
| # | Document | Status |
|---|----------|:------:|
| 00 | [`00-overview.md`](00-overview.md) — this index | ✅ |
| 01 | [`01-architecture-and-decisions.md`](01-architecture-and-decisions.md) — app architecture, FE ADRs, rendering, data-flow | ✅ |
| 02 | [`02-project-structure.md`](02-project-structure.md) — feature-sliced arch, routing, bootstrap | ✅ |
| 03 | [`03-design-system.md`](03-design-system.md) — vibrant tokens, Tailwind, components, furigana (playful direction; pairs with `25`) | ✅ |

### App infrastructure
| # | Document | Status |
|---|----------|:------:|
| 04 | [`04-state-management.md`](04-state-management.md) — React Query + Zustand patterns, cache keys | ✅ |
| 05 | [`05-api-client-and-types.md`](05-api-client-and-types.md) — typed REST client, case-map, error model | ✅ |
| 06 | [`06-websocket-client.md`](06-websocket-client.md) — reconnecting WS client (voice + translator) | ✅ |
| 07 | [`07-auth-and-session.md`](07-auth-and-session.md) — Google login, refresh, route guards | ✅ |
| 08 | [`08-routing-and-navigation.md`](08-routing-and-navigation.md) — route tree, guards, deep links, tab bar | ✅ |
| 09 | [`09-pwa-and-service-worker.md`](09-pwa-and-service-worker.md) — manifest, Workbox, install, update flow | ✅ |
| 10 | [`10-offline-sync-indexeddb.md`](10-offline-sync-indexeddb.md) — idb schema, review queue, sync engine | ✅ |
| 11 | [`11-i18n.md`](11-i18n.md) — i18next ID/EN, locale bundles, formatting, JP handling | ✅ |

### Feature UIs
| # | Document | Status |
|---|----------|:------:|
| 35 | [`35-feature-ai-tutor-realtime.md`](35-feature-ai-tutor-realtime.md) — **F1 AI Tutor** realtime subtitle/typing UI, open-mic, barge-in, scaffold chips | ✅ |
| 13 | [`13-feature-translator.md`](13-feature-translator.md) — **F14** interpreter UI, captions, direction swap | ✅ |
| 14 | [`14-feature-kanji-srs.md`](14-feature-kanji-srs.md) — deck UI, review loop, spoken-reading drill (MVP) | ✅ |
| 18 | [`18-feature-dashboard.md`](18-feature-dashboard.md) — learner progress dashboard | ✅ |
| 19 | [`19-feature-admin.md`](19-feature-admin.md) — cost + quota admin panel | ✅ |

### Build, ship & quality
| # | Document | Status |
|---|----------|:------:|
| 20 | [`20-environment-and-build.md`](20-environment-and-build.md) — Vite config, `VITE_*` env, build optimization, bundle budget | ✅ |
| 21 | [`21-containerization-and-hosting.md`](21-containerization-and-hosting.md) — static hosting (Firebase/Cloudflare) vs nginx container, CDN, headers | ✅ |
| 22 | [`22-deployment-cloudbuild-ci.md`](22-deployment-cloudbuild-ci.md) — **`cloudbuild.yaml`**, preview deploys, env injection | ✅ |
| 23 | [`23-testing.md`](23-testing.md) — Vitest, RTL, MSW (incl. WS mocks), Playwright e2e | ✅ |
| 24 | [`24-accessibility-and-performance.md`](24-accessibility-and-performance.md) — a11y checklist, Core Web Vitals, Lighthouse budgets | ✅ |

### Look & feel (pairs with `03-design-system`)
| # | Document | Status |
|---|----------|:------:|
| 25 | [`25-motion-and-gamification.md`](25-motion-and-gamification.md) — animation stack (Motion/Lottie/confetti), **3D button**, micro-interactions, **streak · XP · 級/段 ranks · kanji crowns · genki energy**, mascot "Jun", reduced-motion | ✅ |
| 26 | [`26-wireframes-and-ux-flows.md`](26-wireframes-and-ux-flows.md) — **low-fi ASCII wireframes** of every screen + nav map (the shared mental model) | ✅ |
| 27 | [`27-feature-kanji-rich-review.md`](27-feature-kanji-rich-review.md) — active recall, kana input, audio, explain, Hanzi Writer strokes | ✅ |

### Lessons & admin (F15)
| # | Document | Status |
|---|----------|:------:|
| 31 | [`31-feature-lessons-path.md`](31-feature-lessons-path.md) — chapter path, start lesson | ✅ 🟡 |
| 32 | [`32-feature-lesson-player.md`](32-feature-lesson-player.md) — eight exercise types, grading UI | ✅ 🟡 |
| 33 | [`33-admin-content-studio.md`](33-admin-content-studio.md) — generate, review, publish | ✅ 🟡 |
| 34 | [`34-admin-console.md`](34-admin-console.md) — desktop admin shell, routes, security | ✅ 🟡 |

---

## 3. App shell & runtime

```mermaid
flowchart TB
    subgraph shell[App shell]
        sw[Service Worker - Workbox]
        idb[(IndexedDB - idb)]
        i18n[i18next ID/EN]
        store[Zustand UI state]
        rq[React Query - server cache]
        client[Typed API client + WS client]
    end
    routes[Routes / feature slices] --> shell
    client -->|REST/WS| api[(our api)]
    sw --> idb
    rq --> idb
```

- **Rendering:** SPA (client-rendered); no SSR for an authed personal tool.
- **Install:** `vite-plugin-pwa` (Workbox) — installable, full-screen, correct mic prompts (X-1).
- **State split:** server state via React Query (persisted to IndexedDB for offline);
  ephemeral UI state via Zustand; durable offline data (review queue, passages) in IndexedDB.
- **Routing:** React Router v7, route-level code-splitting per feature slice.

---

## 4. Feature slices (map to MVP features)

```mermaid
mindmap
  root((PWA))
    ai_tutor
      voice session - WS + mic
      transcript + furigana
    translator
      two-way interpreter - WS
      live captions ID/EN ⇄ JA
      direction swap
    kanji
      due queue - FSRS
      mnemonic card
      recall-first review - doc 27
      spoken-reading drill
    lessons F15
      path + player - grammar and reading surface
    admin
      desktop console - uploads, chapters, reports
    dashboard
      learner progress
    shell
      auth - Google
      i18n ID/EN
      offline + sync
      install
```

> **Won't ship:** RAG tutor chat (F7), furigana reader (F8) — see
> [`docs/02-features.md`](../../docs/02-features.md) §Product scope decisions.

| Slice | Features | Doc |
|-------|----------|-----|
| `features/tutor` | F1 AI Tutor (realtime) | [`35-feature-ai-tutor-realtime.md`](35-feature-ai-tutor-realtime.md) |
| `features/translator` | F14 | [`13-feature-translator.md`](13-feature-translator.md) |
| `features/kanji` | F3, F4, F5 | [`14-feature-kanji-srs.md`](14-feature-kanji-srs.md) |
| `features/lessons` | F15 | [`31-feature-lessons-path.md`](31-feature-lessons-path.md), [`32-feature-lesson-player.md`](32-feature-lesson-player.md) |
| `features/dashboard` | F13 | [`18-feature-dashboard.md`](18-feature-dashboard.md) |
| `features/admin` | F13, F15 admin | [`34-admin-console.md`](34-admin-console.md), [`33-admin-content-studio.md`](33-admin-content-studio.md) |
| `app/` shell, `features/auth` | F9, F12, X-1, X-2 | [`07-auth-and-session.md`](07-auth-and-session.md), [`09-pwa-and-service-worker.md`](09-pwa-and-service-worker.md) |

---

## 5. Conventions

- **TypeScript strict.** No `any`; API responses validated with `zod` at the client edge,
  then mapped `snake_case`→`camelCase` (ADR-006) into view-models.
- **Components:** function components + hooks; co-locate component, hook, and test.
- **Styling:** Tailwind v4 design tokens only; no ad-hoc inline styles
  ([`03-design-system.md`](03-design-system.md)).
- **Data fetching:** never `fetch` in a component — typed hooks (`useTutorAsk`, `useDueCards`)
  over React Query + the api client ([`05-api-client-and-types.md`](05-api-client-and-types.md)).
- **Accessibility:** keyboard-navigable, ARIA on interactive controls, `prefers-reduced-motion`,
  mic state announced; Japanese text `lang="ja"` ([`24-accessibility-and-performance.md`](24-accessibility-and-performance.md)).
- **Errors:** global error boundary + per-query error states mapping the api error catalog
  ([`backend/docs/10-api-contract.md`](../../backend/docs/10-api-contract.md) §3) to localized messages.

---

## 6. Performance & UX budget

| Budget | Target |
|--------|--------|
| First load (cold, mid device) | interactive < 3s |
| Route transition | < 150ms (code-split + prefetch) |
| Voice/translator round-trip felt latency | conversational (Singapore region + streaming partials) |
| Offline boot | full SRS review works with no network |
| Bundle | per-route chunks; furigana analyzer lazy-loaded |

> Detailed budgets + Lighthouse gates in [`24-accessibility-and-performance.md`](24-accessibility-and-performance.md).
> Start from [`01-architecture-and-decisions.md`](01-architecture-and-decisions.md) →
> [`02-project-structure.md`](02-project-structure.md) → [`03-design-system.md`](03-design-system.md).

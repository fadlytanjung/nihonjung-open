# frontend/01 — Architecture & Decisions (Frontend ADRs)

> The PWA's app-level architecture and its **frontend ADRs** (the decisions referenced
> throughout `frontend/docs/`). Complements the cross-cutting ADR-001…014 in
> [`backend/docs/02-tech-stack-and-decisions.md`](../../backend/docs/02-tech-stack-and-decisions.md);
> these are FE-specific (numbered `ADR-F1…`).

---

## 1. Architecture at a glance

```mermaid
flowchart TB
    subgraph shell[App shell - mobile-first, centered on desktop]
        router[Router + guards]
        providers[Query + i18n + Motion + ErrorBoundary]
        appmotion[MotionConfig reducedMotion]
    end
    subgraph data[Data plane]
        rq[React Query - server cache]
        z[Zustand - UI state]
        idb[(IndexedDB - offline)]
        client[Typed REST + WS clients]
    end
    subgraph slices[Feature slices]
        speak[speaking] --- trans[translator] --- kanji[kanji] --- gram[grammar] --- read[reading] --- dash[dashboard] --- admin[admin]
    end
    shell --> data
    slices --> data
    client -->|REST/WS| api[(our api)]
    rq --> idb
```

- **SPA**, client-rendered (no SSR for an authed personal tool).
- **Feature-sliced** (ADR-010 / ADR-F1): each MVP feature ships independently.
- **Server-authoritative, client-optimistic**: React Query + offline queue; the api owns
  truth (FSRS, quotas).
- **One mobile-first UI**, centered in a `max-w-[480px]` column on desktop
  ([`03-design-system.md`](03-design-system.md) §5).

---

## 2. Frontend ADRs

### ADR-F1 — Feature-sliced structure, contract-typed
Organize by `features/*` over `entities/*` over `shared/*`; types derive from the API
contract (generated from OpenAPI). Enforced by ESLint import boundaries
([`02-project-structure.md`](02-project-structure.md)). *Why:* independent, testable slices.

### ADR-F2 — React Query (server) + Zustand (UI) + IndexedDB (durable)
Three distinct state homes, never mixed ([`04-state-management.md`](04-state-management.md)).
*Why:* server state needs caching/revalidation/offline; UI state is ephemeral; the review
queue must survive reloads.

### ADR-F3 — In-memory access token + HttpOnly refresh cookie
No long-lived credential in JS-readable storage; silent refresh
([`07-auth-and-session.md`](07-auth-and-session.md)). *Why:* XSS can't exfiltrate a durable token.

### ADR-F4 — Offline-first for study, online-only for AI
SRS review + downloaded reading work offline (IndexedDB + sync); speaking/translator/RAG
require network and show a clear empty state ([`09`](09-pwa-and-service-worker.md),
[`10`](10-offline-sync-indexeddb.md)). *Why:* honest UX; don't fake AI offline.

### ADR-F5 — Motion (ex-Framer-Motion) as the animation standard; pure-CSS 3D button
Motion for springs/gestures/layout; the most-used button is pure CSS (no JS cost); Lottie +
confetti lazy-loaded; **`prefers-reduced-motion` honored globally**
([`25-motion-and-gamification.md`](25-motion-and-gamification.md)). *Why:* delightful + 60fps +
accessible.

### ADR-F6 — Playful, gamified, **level-free** product voice
Duolingo-tactile + Japanese-themed gamification (streak/XP/級ranks/genki); **never surface
JLPT level (N4/N5) in the UI** — internal metadata only
([`/docs/00-overview.md`](../../docs/00-overview.md) positioning, [`11-i18n.md`](11-i18n.md) voice).
*Why:* motivation for a habit app; broad "travel/life companion" positioning.

### ADR-F7 — Mobile-first, one centered UI on desktop
No separate desktop layout; the phone UI centers in a `max-w-[480px]` device frame
([`03-design-system.md`](03-design-system.md) §5). *Why:* it's a PWA; consistency + thumb
ergonomics over a bespoke desktop layout.

### ADR-F8 — `snake_case` wire ⇄ `camelCase` view-models at the client edge
A single `caseMapper` in the api client (ADR-006); components are camelCase
([`05-api-client-and-types.md`](05-api-client-and-types.md)). *Why:* one mapping boundary, clean
components.

---

## 3. Bootstrap & providers

```tsx
// app/providers.tsx — provider order
export function AppProviders({ children }) {
  return (
    <PersistQueryClientProvider client={queryClient} persistOptions={idbPersist}>
      <AppMotion>            {/* MotionConfig reducedMotion="user" */}
        <I18nextProvider i18n={i18n}>
          <ThemeProvider>
            <ErrorBoundary fallback={<AppError />}>{children}</ErrorBoundary>
          </ThemeProvider>
        </I18nextProvider>
      </AppMotion>
    </PersistQueryClientProvider>
  );
}
```

Startup: register SW → restore persisted query cache → silent token refresh → render.
Sequencing in [`02-project-structure.md`](02-project-structure.md) §5.

---

## 4. Decision index → docs

| ADR | Docs |
|-----|------|
| F1 slices | [`02`](02-project-structure.md) |
| F2 state | [`04`](04-state-management.md), [`10`](10-offline-sync-indexeddb.md) |
| F3 auth | [`07`](07-auth-and-session.md) |
| F4 offline | [`09`](09-pwa-and-service-worker.md), [`10`](10-offline-sync-indexeddb.md) |
| F5 motion | [`25`](25-motion-and-gamification.md), [`24`](24-accessibility-and-performance.md) |
| F6 voice/level-free | [`03`](03-design-system.md), [`11`](11-i18n.md), [`25`](25-motion-and-gamification.md) |
| F7 mobile-centered | [`03`](03-design-system.md) |
| F8 case map | [`05`](05-api-client-and-types.md) |

> Next: [`02-project-structure.md`](02-project-structure.md).

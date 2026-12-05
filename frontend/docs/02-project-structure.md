# frontend/01 — Project Structure

> Feature-sliced architecture (ADR-010): the app is organized by feature, with shared
> `entities/` and `shared/` layers. Each MVP feature is an independently shippable,
> testable slice.

---

## 1. Directory tree

```
frontend/
├── index.html
├── vite.config.ts            # vite + vite-plugin-pwa + path aliases
├── tailwind.config.ts        # design tokens (see /02)
├── tsconfig.json             # strict; path alias @/* -> src/*
├── .env.example              # VITE_* public config (see /06 §5)
└── src/
    ├── main.tsx              # bootstrap: providers, router, i18n, SW register
    ├── app/                  # app-level shell (cross-feature)
    │   ├── router.tsx        # route tree, lazy slices, guards
    │   ├── providers.tsx     # QueryClient, i18n, ErrorBoundary, Theme
    │   ├── layout/           # AppShell, NavBar, OfflineBanner, InstallPrompt
    │   └── guards.tsx        # RequireAuth, RequireRole
    ├── shared/               # framework-agnostic, no feature imports
    │   ├── api/
    │   │   ├── client.ts     # fetch wrapper: auth, refresh, error envelope, case-map
    │   │   ├── ws.ts         # reconnecting WS client (voice)
    │   │   ├── types.ts      # contract types (from /04)
    │   │   └── errors.ts     # ApiError → localized message
    │   ├── ui/               # design-system primitives (Button, Card, Sheet, Toast…)
    │   ├── hooks/            # useOnline, useMediaRecorder, useDebounce
    │   ├── i18n/             # i18next config + locales/{id,en}.json
    │   ├── lib/              # furigana.ts (kuroshiro), date.ts, caseMap.ts
    │   └── offline/          # idb schema + sync engine (see /04)
    ├── entities/            # domain models + their query hooks (shared across slices)
    │   ├── user/            # useMe, types, quota selectors
    │   ├── card/            # Card type, useDueCards, fsrs client wrapper
    │   ├── source/          # library source type + hooks
    │   └── grammar/         # grammar point type + hooks
    ├── features/           # one folder per slice; UI + hooks + tests co-located
    │   ├── auth/            # login button, callback handler, request-access page
    │   ├── speaking/        # VoiceSession, mic, transcript, FeedbackSheet
    │   ├── kanji/           # ReviewQueue, KanjiCard, SpokenReadingDrill
    │   ├── grammar/         # DrillRunner, TutorChat
    │   ├── reading/         # Reader, FuriganaToggle, DefinePopover
    │   ├── dashboard/       # learner dashboard
    │   └── admin/           # cost/quota panel
    └── pages/              # thin route components composing features
        ├── HomePage.tsx  SpeakingPage.tsx  KanjiPage.tsx
        ├── GrammarPage.tsx  ReaderPage.tsx  DashboardPage.tsx  AdminPage.tsx
```

---

## 2. Layer dependency rule

```mermaid
flowchart TD
    pages --> features
    features --> entities
    features --> shared
    entities --> shared
    app --> features
    app --> shared
```

- **Allowed:** `pages → features → entities → shared`. `app/` may import any.
- **Forbidden:** `shared` importing `features`/`entities`; one `feature` importing another
  `feature` (share via `entities/` or `shared/` instead). Enforced by ESLint
  `import/no-restricted-paths`.

```jsonc
// .eslintrc — boundary enforcement
"import/no-restricted-paths": ["error", { "zones": [
  { "target": "src/shared",   "from": ["src/features","src/entities","src/pages","src/app"] },
  { "target": "src/entities", "from": ["src/features","src/pages"] },
  { "target": "src/features/*","from": ["src/features/!(*)"] } // no cross-feature imports
]}]
```

---

## 3. A feature slice anatomy

Each slice is self-contained: UI, hooks, local types, and tests live together.

```
features/kanji/
├── index.ts                  # public surface of the slice (what pages import)
├── ReviewQueuePage.tsx       # or exported component used by pages/
├── components/
│   ├── KanjiCard.tsx         # front/back, mnemonic, example
│   ├── RatingBar.tsx         # again/hard/good/easy
│   └── SpokenReadingDrill.tsx# reuses shared/useMediaRecorder + ws
├── hooks/
│   ├── useReviewSession.ts   # orchestrates due queue + optimistic review + sync
│   └── useSpokenReading.ts   # mic → /srs/review mode=spoken
├── model/
│   └── types.ts              # KanjiCardVM view-model (camelCase)
└── __tests__/
    ├── KanjiCard.test.tsx
    └── useReviewSession.test.ts
```

`index.ts` is the only entry other code imports:
```ts
export { ReviewQueuePage } from "./ReviewQueuePage";
export { useReviewSession } from "./hooks/useReviewSession";
```

---

## 4. Routing (`app/router.tsx`)

```tsx
import { createBrowserRouter, redirect } from "react-router";
import { lazy } from "react";
import { RequireAuth, RequireRole } from "./guards";

const Speaking = lazy(() => import("@/pages/SpeakingPage"));
const Kanji    = lazy(() => import("@/pages/KanjiPage"));
const Grammar  = lazy(() => import("@/pages/GrammarPage"));
const Reader   = lazy(() => import("@/pages/ReaderPage"));
const Dashboard= lazy(() => import("@/pages/DashboardPage"));
const Admin    = lazy(() => import("@/pages/AdminPage"));

export const router = createBrowserRouter([
  { path: "/auth/callback", lazy: () => import("@/features/auth/CallbackRoute") },
  { path: "/request-access", lazy: () => import("@/features/auth/RequestAccess") },
  {
    element: <RequireAuth />,            // gate everything below behind a session
    children: [
      { path: "/", element: <Dashboard /> },
      { path: "/speaking", element: <Speaking /> },
      { path: "/kanji", element: <Kanji /> },
      { path: "/grammar", element: <Grammar /> },
      { path: "/reader/:passageId?", element: <Reader /> },
      {
        element: <RequireRole role="admin" />,
        children: [{ path: "/admin", element: <Admin /> }],
      },
    ],
  },
]);
```

Each `lazy` import is a route-level chunk → meets the route-transition budget.

---

## 5. Bootstrap (`main.tsx`)

```tsx
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { RouterProvider } from "react-router";
import { AppProviders } from "@/app/providers";
import { router } from "@/app/router";
import { registerSW } from "virtual:pwa-register"; // vite-plugin-pwa
import "@/shared/i18n";                              // side-effect: init i18next
import "./index.css";

registerSW({ immediate: true });

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <AppProviders>
      <RouterProvider router={router} />
    </AppProviders>
  </StrictMode>,
);
```

`AppProviders` wires `QueryClientProvider` (with the IndexedDB persister), the i18n
provider, an error boundary, and theme — detailed in [`03-state-and-api-client.md`](05-api-client-and-types.md)
and [`04-pwa-offline-and-i18n.md`](10-offline-sync-indexeddb.md).

> Next: [`02-design-system.md`](03-design-system.md).

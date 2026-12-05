# frontend/08 — Routing & Navigation

> The route tree, guards, lazy slices, deep links, and the mobile tab-bar / desktop rail.
> Built on React Router v7 with route-level code-splitting per feature slice
> ([`02-project-structure.md`](02-project-structure.md) §4). Guards come from
> [`07-auth-and-session.md`](07-auth-and-session.md).

---

## 1. Route map

```mermaid
flowchart TD
    root["/ - RequireAuth"] --> home["/ Dashboard"]
    root --> speak["/speaking - placeholder"]
    root --> trans["/translator"]
    root --> kanji["/kanji"]
    root --> learn["/learn - lessons path"]
    root --> player["/learn/:chapterId - lesson player"]
    root --> admin["/admin/* - AdminShell"]
    pub1["/login - public"]
    pub2["/request-access - public"]
    oauth["/ - OAuthBootstrap exchange"]
```

| Path | Slice | Guard |
|------|-------|-------|
| `/` | dashboard | auth |
| `/learn` | lessons path (F15) | auth + AppShell |
| `/learn/:chapterId` | lesson player (F15) | auth, **outside** AppShell |
| `/speaking` | speaking (placeholder) | auth |
| `/translator` | translator (F14) | auth |
| `/kanji` | kanji SRS (F3/F4/F5) | auth |
| `/grammar` | placeholder (F6 superseded → F15) | auth |
| `/exam`, `/exam/review` | exam practice home, review list (spec 005) | auth + AppShell + `RequireExamAccess` (`/me.exam_access`) |
| `/exam/run/:sessionId` | exam runner and results (spec 005) | auth + `RequireExamAccess`, **outside** AppShell |
| `/admin/exam-access` | who sees exam practice (spec 005) | auth + role=admin |
| `/admin/uploads` | staged upload | auth + role=admin |
| `/admin/materials` | source library | auth + role=admin |
| `/admin/chapters` | chapter registry | auth + role=admin |
| `/admin/chapters/:chapterId` | content studio | auth + role=admin |
| `/admin/reports` | feedback queue | auth + role=admin |
| `/login`, `/request-access` | auth | public |
| `/` (with `?code=`) | Google OAuth exchange | public → auth |

> **Implementation (2026-06):** `app/router.tsx` — OAuth lands on `/` (`OAuthBootstrap`), not
> `/auth/callback`. Admin index redirects to `/admin/uploads`. See [`34-admin-console.md`](34-admin-console.md).

---

## 2. Definition (lazy, guarded)

```tsx
// app/router.tsx
import { createBrowserRouter } from "react-router";
import { RequireAuth, RequireRole } from "./guards";
import { AppLayout } from "./layout/AppLayout";

export const router = createBrowserRouter([
  { path: "/login", lazy: () => import("@/features/auth/LoginRoute") },
  { path: "/auth/callback", lazy: () => import("@/features/auth/CallbackRoute") },
  { path: "/request-access", lazy: () => import("@/features/auth/RequestAccess") },
  {
    element: <RequireAuth />,
    children: [
      {
        element: <AppLayout />,                 // nav chrome (tab bar / rail) + <Outlet/>
        children: [
          { index: true, lazy: () => import("@/pages/DashboardPage") },
          { path: "speaking", lazy: () => import("@/pages/SpeakingPage") },
          { path: "translator", lazy: () => import("@/pages/TranslatorPage") },
          { path: "kanji", lazy: () => import("@/pages/KanjiPage") },
          { path: "grammar", lazy: () => import("@/pages/GrammarPage") },
          { path: "reader/:passageId?", lazy: () => import("@/pages/ReaderPage") },
          {
            element: <RequireRole role="admin" />,
            children: [{ path: "admin", lazy: () => import("@/pages/AdminPage") }],
          },
        ],
      },
    ],
  },
  { path: "*", lazy: () => import("@/pages/NotFoundPage") },
]);
```

Each `lazy` import is a route-level chunk (meets the <150ms transition budget with prefetch).

---

## 3. Navigation chrome

```mermaid
flowchart LR
    subgraph mobile[Mobile - bottom tab bar, thumb zone]
        t1[Speak] --- t2[Translate] --- t3[Kanji] --- t4[Learn] --- t5[You]
    end
    subgraph desktop[>= lg - left rail]
        r1[Dashboard] --- r2[Speaking] --- r3[Translator] --- r4[Kanji] --- r5[Grammar] --- r6[Reader] --- r7[Admin*]
    end
```

```tsx
// app/layout/TabBar.tsx — mobile primary nav (2026-06)
const TABS = [
  { to: "/speaking", icon: MessagesSquare, labelKey: "nav.speak" },
  { to: "/translator", icon: Languages, labelKey: "nav.translate" },
  { to: "/kanji", icon: PenLine, labelKey: "nav.kanji" },
  { to: "/learn", icon: BookOpen, labelKey: "nav.learn" },   // F15 lessons path
  { to: "/", icon: User, labelKey: "nav.you", end: true },
] as const;
```

- **Admin tab** renders only for `role==='admin'` (read from `useMe`).
- `env(safe-area-inset-bottom)` keeps the bar clear of the home indicator on installed PWAs.

---

## 4. Deep links, redirects & state

- **Post-login return:** `RequireAuth` stores the attempted path in `location.state.from`;
  after login the callback navigates there ([`07`](07-auth-and-session.md) §4).
- **Reader deep link:** `/reader/:passageId` opens a specific passage (shareable within the
  app, restored offline if cached).
- **Query-state:** furigana mode / lesson filter live in the UI store, not the URL (kept
  simple); only resource identity is in the path.
- **Scroll restoration:** React Router `ScrollRestoration` for back/forward.

---

## 5. Loading & errors per route
- Each lazy route shows a `Skeleton`/`Spinner` while its chunk loads.
- A route-level `errorElement` catches render/loader errors → friendly retry; the global
  error boundary ([`00-overview.md`](00-overview.md) §5) catches the rest.

## 6. Open questions / to verify
- Prefetch strategy (hover/intent vs eager) for the 5 primary tabs.
- Whether `/grammar` splits tutor vs drills into nested routes or tabs within one page.

> Next: [`09-pwa-and-service-worker.md`](09-pwa-and-service-worker.md).

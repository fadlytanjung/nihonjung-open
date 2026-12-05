# frontend/29 — Notification system (real-time delivery + global popups)

> **Status: §1 + the WS stream shipped; FCM/global-popup host are design.** The PWA side of the
> notification system. §1 documents the interim client-driven streak trigger (shipped). The
> realtime **WebSocket stream is also live** and used for **server-authoritative language sync**:
> `useNotificationStream` (`src/entities/notifications/`) + `notificationsWs.ts` consume
> `user.preferences_changed` and reconcile `ui_lang`; `AppShell` also reconciles `/me → authStore`
> on every fetch so language is server-truth even without a live socket. FCM web push and the
> generic `<NotificationHost>` global-popup integration (§3) remain design. Backend counterpart +
> event/payload schemas: [`backend/docs/35`](../../backend/docs/35-notification-system.md).
>
> Three state homes rule (ADR-F1): server notifications live in **React Query** (persisted to
> IndexedDB for offline catch-up); the *currently-open* popup is **Zustand** (UI). Streak mechanic:
> [`backend/docs/33-streak-and-activity.md`](../../backend/docs/33-streak-and-activity.md).

---

## 1. Phase 0 — interim client-driven streak (shipped)

Until the backend emits notifications (`backend/docs/35` Phase 1), the streak celebration is
evaluated on the client from `GET /dashboard`. The logic lives in one global hook so it fires on
**any** menu, not just the dashboard.

**Files:**
- [`src/entities/dashboard/useStreakCelebration.ts`](../src/entities/dashboard/useStreakCelebration.ts)
  — the global hook.
- [`src/app/layout/AppShell.tsx`](../src/app/layout/AppShell.tsx) — mounts it once and renders the
  `<StreakCelebration>` overlay above the whole phone column.

**Two rules it enforces:**

1. **Evaluate on every route change.** The hook invalidates the `dashboard` query on every
   `pathname` change, so finishing a kanji round or a translator session (which flips the streak
   server-side) is picked up the moment the user navigates away — matching the product spec
   ("when the user moves to another menu the popup appears").
2. **Celebrate only a *fresh* transition to active — never a bare login.** The first **settled**
   (non-fetching) dashboard read of the app session is a **baseline**: if the streak is already
   `active` at entry (earned earlier today / another device) the hook silently acknowledges it
   (writes the once-per-day `localStorage` guard) and shows nothing. It celebrates only when a
   *later* settled read shows `active` after a non-active baseline. Waiting for `!isFetching`
   avoids reacting to stale React-Query cache (the bug that made the modal pop on login).

```text
app open ─▶ first settled /dashboard read = BASELINE
             ├─ active?  → acknowledge silently (no modal), mark today done
             └─ broken/at_risk? → remember baseline, await a transition
route change ─▶ invalidate /dashboard ─▶ settled read
             └─ now active AND not celebrated today → 🔥 celebrate once
```

This is intentionally throwaway: once `backend/docs/35` Phase 1 lands, the `localStorage`
guess + `streak_state` diffing is replaced by reading the server's authoritative "unread
`streak.earned` for today" (§3). The `<StreakCelebration>` component and its global mount point
stay; only the *decision* moves to the server.

---

## 2. Real-time delivery layer (design)

Once the backend publishes notifications (`backend/docs/35` §5), the client needs to (a) catch up
on anything it missed and (b) receive new notifications live while open.

### 2.1 Transport choice — WebSocket vs FCM web push

We use **both**, for different states. They are complementary, not alternatives:

| | **WebSocket** (`WS /notifications/stream`) | **FCM web push** |
|---|---|---|
| When | tab **open & focused/backgrounded** | tab **closed** or browser not running |
| Latency | instant (already-open socket) | seconds (push service hop) |
| Delivers to | the live React tree → popups/toasts | the **service worker** → OS notification |
| iOS support | yes (Safari) | **only installed PWA, iOS 16.4+** — fragile, opt-in |
| Cost/complexity | reuse the existing WS client infra (`06`) | needs VAPID keys, SW handler, permission UX |

**Decision:** WebSocket is the **primary** in-app channel (it powers the live streak modal and
toasts and is the only one that can render an in-page celebration). FCM is the **secondary**
background channel — best-effort re-engagement when the app is closed (e.g. "your streak freeze
breaks tonight"). We **do not** depend on FCM for correctness: every notification is also
persisted and fetched via `GET /notifications` on the next open, so a user who denied push (or is
on a non-PWA iOS Safari) still sees everything in-app.

> Rationale for not choosing FCM-only: it can't render an in-page modal, its iOS support requires
> an installed PWA, and permission prompts hurt the first-run experience. Reusing our WS client
> keeps the live path simple and aligned with the translator/speaking sockets.

### 2.2 Connect / catch-up sequence

```mermaid
sequenceDiagram
  participant SW as Service Worker
  participant C as PWA app
  participant A as api
  C->>A: WS connect /notifications/stream
  C->>A: GET /notifications unread=true
  A-->>C: missed notifications (catch-up)
  C->>C: dedupe on notification_id, enqueue
  A-->>C: WS frame (new notification)
  C->>C: enqueue, render by type
  Note over SW: tab closed later
  A-->>SW: FCM web push
  SW->>SW: showNotification (OS-level)
```

On every (re)connect the client first GETs unread, then trusts the socket for live frames.
Dedupe on `notification_id` makes the catch-up/live overlap harmless (the server already deduped
on `dedupe_key`, so at most one `streak.earned` per day ever exists).

---

## 3. Global state integration (popup without breaking the UI)

A notification must be able to surface a popup over *any* route without the active page knowing or
re-rendering badly. Structure:

- **`useNotificationsQuery`** (React Query, persisted) — the durable list (`GET /notifications`),
  the source for the bell/badge count and the history panel. Survives reload + offline.
- **`useNotificationStream`** — opens the WS, pushes incoming frames into the query cache
  (`queryClient.setQueryData`) so the badge and any open list update reactively, and **routes
  high-priority types into the UI store**.
- **`notificationStore`** (Zustand) — holds only the *currently presented* item:
  `{ activePopup: Notification | null, dismiss() }`. A single global `<NotificationHost>` mounted
  in `AppShell` (next to `<StreakCelebration>`) renders the right component per `type`
  (`streak.earned` → flame modal, `info` → toast, `nudge` → snackbar).

```text
WS frame ─▶ useNotificationStream
            ├─ setQueryData(['notifications'], merge)   // badge + list (React Query)
            └─ if priority === 'celebrate'
                 notificationStore.present(n)           // Zustand → <NotificationHost>
```

Why this split (ADR-F1): the **durable** truth is server state in React Query; the **ephemeral**
"what's on screen right now" is UI state in Zustand. The active page renders inside `<Outlet/>`
and is never unmounted or reflowed — the host overlays it (fixed, `z-50`, honors
`prefers-reduced-motion` like the existing `StreakCelebration`). A queue in the store serializes
bursts so two celebrations don't stack.

When this lands, `useStreakCelebration` (§1) collapses into a thin selector: "is there an unread
`streak.earned`?" → present it; the route-change polling and `localStorage` baseline are deleted.

### 3.1 Service-worker / FCM wiring (Phase 3)

- Register the FCM SW alongside the existing `vite-plugin-pwa` service worker (one SW, an added
  `push` + `notificationclick` handler).
- Token lifecycle: request permission **lazily** (after a positive moment, e.g. the first streak
  celebration — never on first load), then `POST /notifications/push/subscribe` with the token;
  refresh on `tokenrefresh`.
- `notificationclick` focuses/opens the PWA and deep-links by `type` (e.g. streak → `/dashboard`).

---

## 4. Acceptance criteria (client)

- The streak modal fires on the **first menu change after** a qualifying achievement, on any
  route, and **never** on a bare login (§1).
- With the real-time layer (§2+): a notification received live renders within the open app without
  navigating; one received while closed appears on next open via catch-up; the bell badge count
  always equals server unread.
- Duplicate frames (catch-up + live, or reconnect) never double-render (`notification_id` dedupe).
- Everything honors `prefers-reduced-motion` and WCAG-AA; the popup overlay never traps focus
  permanently (Escape / backdrop dismiss), per `24`.

---

> See also: streak mechanic [`backend/docs/33`](../../backend/docs/33-streak-and-activity.md) ·
> backend pipeline + schemas [`backend/docs/35`](../../backend/docs/35-notification-system.md) ·
> WS client infra [`06-websocket-client.md`](06-websocket-client.md) ·
> state homes [`04-state-management.md`](04-state-management.md) ·
> motion/gamification [`25-motion-and-gamification.md`](25-motion-and-gamification.md).

# frontend/07 — Auth & Session

> Google login on the client, the **in-memory access token + HttpOnly refresh cookie** model
> (ADR-004 / [`backend/docs/12-security-and-quota.md`](../../backend/docs/12-security-and-quota.md) §3),
> silent refresh, and the route guards that gate the app. The PWA holds **no provider keys**
> and stores **no long-lived credential in JS-readable storage**.

---

## 1. Session model

```mermaid
flowchart LR
    A[Click Sign in with Google] --> B[GET /auth/login → Google]
    B --> C["/auth/callback to tokens"]
    C --> D[refresh cookie set HttpOnly]
    C --> E[access token handed to app, kept in memory]
    E --> F[api calls Bearer access]
    F -->|401| G[POST /auth/refresh via cookie]
    G -->|ok| E
    G -->|fail| H[clear → /login]
```

| Token | Where it lives | Why |
|-------|----------------|-----|
| access | **memory only** (module variable / Zustand, never localStorage) | XSS can't exfiltrate a long-lived cred |
| refresh | **HttpOnly cookie** (not JS-readable) | rotation + theft detection server-side |

On reload the access token is gone → the app silently calls `/auth/refresh` (cookie) to mint
a new one before first render.

---

## 2. Session module

```ts
// features/auth/session.ts
let accessToken: string | null = null;
let refreshing: Promise<boolean> | null = null;

export const getAccessToken = () => accessToken ?? "";
export const setAccessToken = (t: string | null) => { accessToken = t; };

export async function refreshAccessToken(): Promise<boolean> {
  // de-dupe concurrent refreshes (many 401s at once → one refresh)
  refreshing ??= (async () => {
    try {
      const res = await fetch(`${import.meta.env.VITE_API_BASE_URL}/auth/refresh`, {
        method: "POST", credentials: "include",
      });
      if (!res.ok) return false;
      const { access_token } = await res.json();
      setAccessToken(access_token);
      return true;
    } finally { refreshing = null; }
  })();
  return refreshing;
}

export function clearSession() {
  setAccessToken(null);
  // best-effort server revoke; cookie cleared by server
  fetch(`${import.meta.env.VITE_API_BASE_URL}/auth/logout`, { method: "POST", credentials: "include" });
}
```

- **Refresh de-duplication:** a burst of 401s (e.g. on app load) collapses into one
  `/auth/refresh` call. The api client retries the original request after it resolves
  ([`05-api-client-and-types.md`](05-api-client-and-types.md) §3).

---

## 3. Bootstrapping the session (before first protected render)

```tsx
// features/auth/useBootstrapSession.ts
import { useEffect, useState } from "react";
import { refreshAccessToken, getAccessToken } from "./session";

export function useBootstrapSession() {
  const [state, setState] = useState<"loading"|"authed"|"anon">("loading");
  useEffect(() => {
    (async () => {
      if (getAccessToken()) return setState("authed");
      const ok = await refreshAccessToken();   // try the cookie
      setState(ok ? "authed" : "anon");
    })();
  }, []);
  return state;
}
```

---

## 4. Login & callback

```tsx
// features/auth/LoginButton.tsx
export function LoginButton({ redirect = "/" }: { redirect?: string }) {
  const href = `${import.meta.env.VITE_API_BASE_URL}/auth/login?redirect=${encodeURIComponent(redirect)}`;
  return <a href={href}><Button size="lg">Sign in with Google</Button></a>;
}
```

```tsx
// features/auth/CallbackRoute.tsx  (route: /auth/callback)
// The api set the refresh cookie and handed back the access token (fragment or one-time code).
export function CallbackRoute() {
  const nav = useNavigate();
  useEffect(() => {
    (async () => {
      const access = consumeAccessFromHandoff();      // read fragment / exchange one-time code
      if (access) { setAccessToken(access); nav(redirectTarget() ?? "/", { replace: true }); }
      else nav("/login", { replace: true });
    })();
  }, []);
  return <FullScreenSpinner />;
}
```

> The exact handoff (URL fragment vs short-lived one-time code) is finalized with
> [`backend/docs/11-auth-service.md`](../../backend/docs/11-auth-service.md) §8. Either way the
> access token never lands in `localStorage` or a logged query string.

---

## 5. Route guards

```tsx
// app/guards.tsx
import { Navigate, Outlet, useLocation } from "react-router";
import { useBootstrapSession } from "@/features/auth/useBootstrapSession";
import { useMe } from "@/entities/user/useMe";

export function RequireAuth() {
  const s = useBootstrapSession();
  const loc = useLocation();
  if (s === "loading") return <FullScreenSpinner />;
  if (s === "anon") return <Navigate to="/login" state={{ from: loc.pathname }} replace />;
  return <Outlet />;
}

export function RequireRole({ role }: { role: "admin" | "learner" }) {
  const { data: me, isLoading } = useMe();
  if (isLoading) return <FullScreenSpinner />;
  if (me?.role !== role) return <Navigate to="/" replace />;   // learner hitting /admin → home
  return <Outlet />;
}
```

`RequireAuth` wraps the whole app; `RequireRole role="admin"` wraps `/admin`
([`02-project-structure.md`](02-project-structure.md) §4).

---

## 6. Request-access & errors

- **Non-allowlisted:** the api redirects to `/request-access`; the route shows a friendly
  "ask the owner for access" page (story 0-1) — no session is created.
- **`unauthenticated` mid-use:** the api client clears the session and routes to `/login`,
  preserving the attempted path in router state for post-login return.
- **WebSocket auth:** voice/translator pass `getAccessToken()` in their `start` frame
  ([`06-websocket-client.md`](06-websocket-client.md)); if it's expired they refresh first.

---

## 7. Acceptance criteria (trace F9 / story 0-1, X-3)
| AC | Test |
|----|------|
| Login → app; reload keeps session via refresh | `session.bootstrap.test` |
| Non-allowlisted → request-access page | e2e `auth.denied.spec` |
| Access token never in localStorage/sessionStorage | `no-token-storage.test` (asserts storage empty) |
| Learner can't reach /admin | `RequireRole.test` |

---

## 7b. Cross-device preferences

`PATCH /me/preferences` shallow-merges learner prefs (e.g. `{ "kanji_smart_order": true }`).
Hook: `entities/user/useKanjiSmartOrder.ts` — Kanji review "Smart order" toggle syncs across devices.
See [`backend/docs/10-api-contract.md`](../../backend/docs/10-api-contract.md) §4.

---

## 7c. Implementation note (2026-06)

The normative model above is **access in memory + HttpOnly refresh cookie**. Current code uses
`store/authStore.ts` (Zustand **persist → localStorage**) + `lib/authApi.ts` — track as known drift
until refactored to match ADR-004. Guards read `authStore.user.role` (not a live `useMe()` fetch).

## 8. Open questions / to verify
- Token handoff mechanism (fragment vs one-time code) with backend §8.
- Whether `me` should be prefetched during bootstrap to avoid a guard flash.

> Next: [`08-routing-and-navigation.md`](08-routing-and-navigation.md).

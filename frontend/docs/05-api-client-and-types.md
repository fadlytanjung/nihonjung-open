# frontend/05 — API Client & Types

> The single typed REST client every entity hook uses: auth header injection, silent
> refresh-on-401, the uniform error envelope, `snake_case`→`camelCase` mapping at the edge
> (ADR-006), and `zod` validation. Types derive from the contract
> ([`backend/docs/10-api-contract.md`](../../backend/docs/10-api-contract.md)).

---

## 1. Where types come from

The backend serves an OpenAPI doc (FastAPI). We generate the wire types and keep hand-written
view-model types separate:

```bash
# package.json script
"gen:api": "openapi-typescript http://localhost:8080/api/v1/openapi.json -o src/shared/api/wire.ts"
```

- `shared/api/wire.ts` — **generated** `snake_case` wire types (do not edit).
- `shared/api/types.ts` — **hand-written** `camelCase` view-models used by components.
- A `caseMapper` converts wire↔view at the client boundary so the rest of the app is camelCase
  without leaking snake_case.

> Generating from OpenAPI keeps FE/BE in lockstep; a CI check fails if `wire.ts` is stale
> ([`22-deployment-cloudbuild-ci.md`](22-deployment-cloudbuild-ci.md)).

---

## 2. Case mapping (ADR-006)

```ts
// shared/lib/caseMap.ts
type Camelize<S extends string> =
  S extends `${infer H}_${infer T}` ? `${H}${Capitalize<Camelize<T>>}` : S;

export function camelize<T>(input: unknown): T {
  if (Array.isArray(input)) return input.map(camelize) as T;
  if (input && typeof input === "object") {
    return Object.fromEntries(
      Object.entries(input).map(([k, v]) => [k.replace(/_([a-z])/g, (_, c) => c.toUpperCase()), camelize(v)])
    ) as T;
  }
  return input as T;
}
export function snakeize<T>(input: unknown): T { /* inverse, for request bodies */ }
```

Requests are `snakeize`d before send; responses `camelize`d after parse. The boundary is the
api client — nowhere else.

---

## 3. The client

```ts
// shared/api/client.ts
import { z } from "zod";
import { camelize, snakeize } from "@/shared/lib/caseMap";
import { getAccessToken, refreshAccessToken, clearSession } from "@/features/auth/session";
import { ApiError } from "./errors";

const BASE = import.meta.env.VITE_API_BASE_URL;

interface Opts { query?: Record<string, unknown>; body?: unknown; schema?: z.ZodType; signal?: AbortSignal; }

async function request<T>(method: string, path: string, opts: Opts = {}, retry = true): Promise<T> {
  const url = new URL(BASE + path);
  for (const [k, v] of Object.entries(opts.query ?? {}))
    if (v != null) url.searchParams.set(k, String(v));

  const res = await fetch(url, {
    method,
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${getAccessToken()}`,
    },
    body: opts.body ? JSON.stringify(snakeize(opts.body)) : undefined,
    credentials: "include",            // send the refresh cookie
    signal: opts.signal,
  });

  // silent refresh on 401, retry once
  if (res.status === 401 && retry) {
    const ok = await refreshAccessToken();
    if (ok) return request<T>(method, path, opts, false);
    clearSession();
    throw new ApiError({ code: "unauthenticated", message: "Session expired", request_id: "" });
  }

  if (!res.ok) throw await ApiError.fromResponse(res);
  if (res.status === 204) return undefined as T;

  const json = camelize<unknown>(await res.json());
  return (opts.schema ? opts.schema.parse(json) : json) as T;   // zod validates shape at runtime
}

export const api = {
  get:  <T>(p: string, o?: Opts) => request<T>("GET", p, o),
  post: <T>(p: string, body?: unknown, o?: Opts) => request<T>("POST", p, { ...o, body }),
  patch:<T>(p: string, body?: unknown, o?: Opts) => request<T>("PATCH", p, { ...o, body }),
  del:  <T>(p: string, o?: Opts) => request<T>("DELETE", p, o),
};
```

- **Silent refresh:** a 401 triggers `POST /auth/refresh` (using the HttpOnly cookie); on
  success the original request retries once, else the session clears and the app routes to
  login ([`07-auth-and-session.md`](07-auth-and-session.md)).
- **`credentials: "include"`** so the refresh cookie rides along; CORS on the api allows it.
- **`zod` schema** (optional per call) validates the response at runtime — catches contract
  drift in dev/CI before it becomes a render crash.

---

## 4. Error model

```ts
// shared/api/errors.ts
export interface ApiErrorBody { error: { code: string; message: string; details?: unknown; request_id: string } }

export class ApiError extends Error {
  code: string; details?: unknown; requestId: string; status?: number;
  constructor(e: ApiErrorBody["error"], status?: number) {
    super(e.message); this.code = e.code; this.details = e.details; this.requestId = e.request_id; this.status = status;
  }
  static async fromResponse(res: Response): Promise<ApiError> {
    try { const b = (await res.json()) as ApiErrorBody; return new ApiError(b.error, res.status); }
    catch { return new ApiError({ code: "service_unavailable", message: res.statusText, request_id: "" }, res.status); }
  }
}

export const isAuthError = (e: unknown) => e instanceof ApiError && e.code === "unauthenticated";
export const isQuotaError = (e: unknown) => e instanceof ApiError && e.code === "quota_exceeded";
```

The error `code` (stable catalog, contract §3) maps to a **localized** message via i18next
([`11-i18n.md`](11-i18n.md)); `quota_exceeded` drives the "limit reached" UI;
`unauthenticated` routes to login.

---

## 5. Typed hooks consume the client

```ts
// entities/grammar/useTutorAsk.ts
import { useMutation } from "@tanstack/react-query";
import { z } from "zod";
import { api } from "@/shared/api/client";

const TutorAnswer = z.object({
  answer: z.string(),
  citations: z.array(z.object({ sourceId: z.string(), fileName: z.string(), page: z.number(), lesson: z.number().nullable() })),
  examples: z.array(z.object({ ja: z.string(), furigana: z.string().nullable(), gloss: z.string().nullable() })),
  grounded: z.boolean(),
});

export const useTutorAsk = () =>
  useMutation({ mutationFn: (body: { question: string; uiLang?: "id"|"en"; lesson?: number }) =>
    api.post("/tutor/ask", body, { schema: TutorAnswer }) });
```

Quota headers (`X-RateLimit-Remaining-*`) are read from responses where present and surfaced
to the UI via the ui store ([`04-state-management.md`](04-state-management.md)).

## 6. Open questions / to verify
- Generate zod schemas from OpenAPI (e.g. `openapi-zod-client`) vs hand-writing the few we
  validate — likely generate to avoid drift.
- Idempotency-Key header wiring for offline-replayed mutations (sync uses `client_id` in body;
  decide if the header is also needed).

> Next: [`06-websocket-client.md`](06-websocket-client.md).

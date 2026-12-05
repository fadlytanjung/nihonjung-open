# frontend/04 — State Management

> How the PWA holds state: **React Query** for server state (cached, revalidated, persisted
> offline), **Zustand** for ephemeral UI state, and **IndexedDB** for durable offline data
> ([`10-offline-sync-indexeddb.md`](10-offline-sync-indexeddb.md)). The server is authoritative;
> the client is an optimistic cache.

---

## 1. Three kinds of state (don't mix them)

| Kind | Tool | Examples |
|------|------|----------|
| **Server state** | React Query | `me`, due cards, scenarios, sources, dashboard, tutor answers |
| **Ephemeral UI** | Zustand | open sheet, current furigana mode, mic state, toast queue, active locale |
| **Durable offline** | IndexedDB (idb) | review queue, downloaded passages, cached card snapshots |

Rule: never duplicate server state into Zustand. If it comes from the api, it lives in React
Query; components select from there.

---

## 2. QueryClient + offline persistence

```tsx
// app/providers.tsx
import { QueryClient } from "@tanstack/react-query";
import { PersistQueryClientProvider } from "@tanstack/react-query-persist-client";
import { createIDBPersister } from "@/shared/offline/persister";

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 60_000,          // 1 min: avoid refetch storms
      gcTime: 24 * 60 * 60_000,   // keep cache a day for offline
      retry: (count, err) => !isAuthError(err) && count < 2,
      refetchOnWindowFocus: false,
      networkMode: "offlineFirst", // serve cache when offline, queue mutations
    },
    mutations: { networkMode: "offlineFirst" },
  },
});

export function AppProviders({ children }: { children: React.ReactNode }) {
  return (
    <PersistQueryClientProvider
      client={queryClient}
      persistOptions={{ persister: createIDBPersister(), maxAge: 24 * 60 * 60_000,
        dehydrateOptions: { shouldDehydrateQuery: (q) => q.queryKey[0] !== "tutor" } }} // don't persist chat
    >
      {children}
    </PersistQueryClientProvider>
  );
}
```

- **`networkMode: "offlineFirst"`** → queries resolve from cache offline; mutations are paused
  and resumed on reconnect (used by SRS sync).
- The **IDB persister** stores the dehydrated cache so a cold offline launch still shows due
  cards + downloaded readings (story X-2).

---

## 3. Query key factory (typed, centralized)

```ts
// shared/api/queryKeys.ts
export const qk = {
  me: () => ["me"] as const,
  scenarios: () => ["scenarios"] as const,
  due: (deck?: string) => ["srs", "due", deck ?? "all"] as const,
  kanji: (char: string) => ["kanji", char] as const,
  grammarPoints: (lesson?: number) => ["grammar", "points", lesson ?? "all"] as const,
  sources: () => ["library", "sources"] as const,
  dashboard: () => ["dashboard"] as const,
  passage: (id: string, furigana: string) => ["reader", id, furigana] as const,
  adminUsage: (from: string, to: string) => ["admin", "usage", from, to] as const,
};
```

One factory = no stringly-typed keys, exhaustive invalidation. Entities own their hooks
(`entities/card/useDueCards.ts`, `entities/user/useMe.ts`) wrapping these keys + the api
client.

---

## 4. Entity hooks (the only fetch surface)

```ts
// entities/user/useMe.ts
import { useQuery } from "@tanstack/react-query";
import { api } from "@/shared/api/client";
import { qk } from "@/shared/api/queryKeys";

export const useMe = () => useQuery({ queryKey: qk.me(), queryFn: () => api.get("/me") });

// entities/card/useDueCards.ts
export const useDueCards = (deck?: string) =>
  useQuery({ queryKey: qk.due(deck), queryFn: () => api.get("/srs/due", { query: { deck } }) });
```

Components never call `api` directly — only via hooks. This keeps caching, error mapping, and
types consistent.

---

## 5. Optimistic SRS review (offline-friendly)

```ts
// features/kanji/hooks/useReviewMutation.ts
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { enqueueReview } from "@/shared/offline/reviewQueue";   // see frontend/10
import { applyFsrsLocally } from "@/entities/card/fsrs";        // ts-fsrs client mirror
import { qk } from "@/shared/api/queryKeys";

export function useReviewMutation(deck?: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (v: ReviewInput) => {
      await enqueueReview(v);          // durable: survives reload/offline; synced later
      return v;
    },
    onMutate: async (v) => {
      await qc.cancelQueries({ queryKey: qk.due(deck) });
      const prev = qc.getQueryData(qk.due(deck));
      // optimistic: recompute next due with ts-fsrs and drop/reorder the card
      qc.setQueryData(qk.due(deck), (old) => optimisticAdvance(old, v, applyFsrsLocally));
      return { prev };
    },
    onError: (_e, _v, ctx) => ctx && qc.setQueryData(qk.due(deck), ctx.prev),
    // server reconciles authoritative FSRS state on sync (see frontend/10 + backend/24)
  });
}
```

The client uses **`ts-fsrs`** only for the *optimistic* next-due; the **server is
authoritative** (ADR-005) and corrects state on `POST /srs/sync`.

---

## 6. Zustand for UI state

```ts
// shared/ui/uiStore.ts
import { create } from "zustand";

interface UiState {
  furiganaMode: "off" | "all" | "smart";
  locale: "id" | "en";
  toast: { id: string; kind: "success" | "error" | "info"; msg: string }[];
  setFurigana: (m: UiState["furiganaMode"]) => void;
  pushToast: (t: Omit<UiState["toast"][number], "id">) => void;
}

export const useUi = create<UiState>((set) => ({
  furiganaMode: "smart",
  locale: (localStorage.getItem("locale") as "id" | "en") ?? "id",
  toast: [],
  setFurigana: (furiganaMode) => set({ furiganaMode }),
  pushToast: (t) => set((s) => ({ toast: [...s.toast, { ...t, id: crypto.randomUUID() }] })),
}));
```

Persisted-by-choice slices (locale, furigana mode) write through to `localStorage`/`me`;
transient slices (toast, sheet open) stay in memory.

---

## 7. Invalidation map

| After | Invalidate |
|-------|-----------|
| review/sync | `qk.due(*)`, `qk.dashboard()` |
| mint cards from speaking feedback | `qk.due(*)` |
| edit/regenerate mnemonic | `qk.kanji(char)` |
| admin quota patch | `qk.adminUsage(*)`, target user's `me` (if self) |
| ingest finished (poll/refetch) | `qk.sources()` |

## 8. Open questions / to verify
- React Query persister granularity vs IndexedDB size limits on mobile Safari.
- Whether tutor chat history should persist per-thread (currently excluded from dehydrate).

> Next: [`05-api-client-and-types.md`](05-api-client-and-types.md).

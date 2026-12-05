# frontend/10 — Offline Sync & IndexedDB

> The durable offline layer: the IndexedDB schema (via `idb`), the **review queue**, the
> React Query persister, and the **sync engine** that flushes queued reviews to
> `POST /srs/sync` on reconnect. Server is authoritative on FSRS state (ADR-005); the client
> is an optimistic, eventually-consistent cache.

---

## 1. Stores (IndexedDB)

```ts
// shared/offline/db.ts
import { openDB, type DBSchema } from "idb";

interface NihonDB extends DBSchema {
  reviewQueue: {                       // pending reviews awaiting sync
    key: string;                       // client_id (uuid)
    value: QueuedReview;
    indexes: { "by-reviewedAt": string };
  };
  passages: {                          // downloaded reader passages (offline reading)
    key: string;                       // passageId
    value: { id: string; furigana: string; data: unknown; savedAt: string };
  };
  cardSnapshots: {                     // last-known card payloads for offline review UI
    key: string;                       // cardId
    value: unknown;
  };
  queryCache: { key: string; value: unknown };   // React Query persister bucket
}

export const dbp = openDB<NihonDB>("nihonjung", 1, {
  upgrade(db) {
    const rq = db.createObjectStore("reviewQueue", { keyPath: "clientId" });
    rq.createIndex("by-reviewedAt", "reviewedAt");
    db.createObjectStore("passages", { keyPath: "id" });
    db.createObjectStore("cardSnapshots", { keyPath: "cardId" });
    db.createObjectStore("queryCache");
  },
});
```

```ts
interface QueuedReview {
  clientId: string;                    // idempotency key → server uq_review_logs_client
  cardId: string;
  rating: 1 | 2 | 3 | 4;
  mode: "recognition" | "production" | "spoken";
  reviewedAt: string;                  // client time — the merge ordering key (ADR-005)
  syncing?: boolean;
}
```

---

## 2. Enqueue (called by the optimistic review mutation)

```ts
// shared/offline/reviewQueue.ts
import { dbp } from "./db";

export async function enqueueReview(r: Omit<QueuedReview, "clientId"> & { clientId?: string }) {
  const db = await dbp;
  const item: QueuedReview = { clientId: r.clientId ?? crypto.randomUUID(), ...r };
  await db.put("reviewQueue", item);          // durable: survives reload/crash/offline
  return item.clientId;
}

export async function pendingReviews(): Promise<QueuedReview[]> {
  const db = await dbp;
  return (await db.getAllFromIndex("reviewQueue", "by-reviewedAt"));   // time order
}
```

The review mutation ([`04-state-management.md`](04-state-management.md) §5) enqueues here and
updates the React Query cache optimistically. Nothing is lost if the app closes mid-review.

---

## 3. Sync engine

```mermaid
flowchart TD
    A[reconnect / app focus / periodic] --> B{queue empty?}
    B -->|yes| Z[done]
    B -->|no| C[read pending ordered by reviewedAt]
    C --> D[POST /srs/sync - batch of <=500 with client_id]
    D -->|200| E[adopt authoritative fsrs_state/next_due]
    E --> F[delete applied client_ids from queue]
    F --> G[record conflicts for UI]
    D -->|network fail| H[keep queue, retry with backoff]
```

```ts
// shared/offline/syncEngine.ts
import { api } from "@/shared/api/client";
import { dbp } from "./db";
import { pendingReviews } from "./reviewQueue";

let running = false;

export async function syncReviews(queryClient: QueryClient) {
  if (running || !navigator.onLine) return;
  running = true;
  try {
    const pending = await pendingReviews();
    for (const batch of chunk(pending, 500)) {                 // contract caps batch at 500
      const res = await api.post("/srs/sync", {
        reviews: batch.map(({ clientId, cardId, rating, reviewedAt, mode }) =>
          ({ client_id: clientId, card_id: cardId, rating, reviewed_at: reviewedAt, mode })),
      });
      const db = await dbp;
      for (const a of res.applied) {
        await db.delete("reviewQueue", a.clientId);            // idempotent: safe to repeat
        patchCardCache(queryClient, a);                        // adopt server fsrs_state/next_due
      }
      if (res.conflicts.length) surfaceConflicts(res.conflicts);
    }
    queryClient.invalidateQueries({ queryKey: ["dashboard"] });
  } finally { running = false; }
}
```

**Triggers:** `online` event, window focus, and a light interval while the app is open. The
server's `client_id` idempotency means a half-applied batch (e.g. dropped response) re-syncs
without double-applying ([`backend/docs/24-srs-fsrs-service.md`](../../backend/docs/24-srs-fsrs-service.md) §4).

---

## 4. Wiring it up

```tsx
// app/providers.tsx (excerpt)
useEffect(() => {
  const trigger = () => syncReviews(queryClient);
  window.addEventListener("online", trigger);
  window.addEventListener("focus", trigger);
  const id = setInterval(trigger, 60_000);
  trigger();                                   // attempt on load
  return () => { window.removeEventListener("online", trigger);
                 window.removeEventListener("focus", trigger); clearInterval(id); };
}, [queryClient]);
```

---

## 5. React Query persister

```ts
// shared/offline/persister.ts — dehydrated cache → IndexedDB (offline cold boot)
import { dbp } from "./db";
export function createIDBPersister() {
  return {
    persistClient: async (c) => (await dbp).put("queryCache", c, "rq"),
    restoreClient: async () => (await dbp).get("queryCache", "rq"),
    removeClient: async () => (await dbp).delete("queryCache", "rq"),
  };
}
```

Lets due cards + dashboard render on a cold **offline** launch (the persisted cache hydrates
React Query before any network).

---

## 6. Conflicts & eviction
- **Conflicts** (e.g. card deleted server-side): reported in `res.conflicts`, dropped from the
  queue, shown once in a toast — rare and non-blocking.
- **Storage pressure:** passages have a max-entries cap (LRU eviction); the review queue is
  never evicted (it's source-of-truth-pending). On iOS, where storage can be evicted, sync
  runs aggressively on focus to minimize the window.

## 7. Acceptance criteria (trace X-2, stories 2-4)
| AC | Test |
|----|------|
| Offline reviews persist + sync on reconnect | `syncEngine.test` + e2e |
| Double-sync doesn't double-apply | `sync.idempotent.test` |
| Cold offline launch shows due cards | e2e `offline.coldboot.spec` |

## 8. Open questions / to verify
- Background Sync API (true background flush) vs. in-app triggers — iOS support gaps.
- IndexedDB quota handling + user messaging when storage is full.

> Next: [`11-i18n.md`](11-i18n.md).

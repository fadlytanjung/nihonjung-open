# backend/35 — Notification system (event-driven, Pub/Sub-backed)

> **Status: Phase 1–2 partially shipped (language sync), rest is design.** The realtime core is
> live and used for **server-authoritative language sync**: the `notifications` table, the bus +
> pub/sub transport, the WS stream, REST catch-up, and the `user.preferences_changed` emit on a
> `PATCH /me` language change all exist and are covered by a headless e2e
> (`backend/scripts/e2e/`). The streak/achievement notification types + GCP fan-out in prod +
> FCM remain design (the phasing in §6 tracks what's done). This doc is the comprehensive design
> for the full pipeline. Frontend counterpart:
> [`frontend/docs/29-notification-system.md`](../../frontend/docs/29-notification-system.md).
>
> **Implemented modules:** transport `app/providers/pubsub.py` · bus `app/realtime/bus.py` ·
> persistence `app/repositories/notification_repo.py` + `app/models/notification.py` (migration
> `0033_notifications`) · orchestration `app/services/notification_service.py` · surface
> `app/routers/notifications.py` · emit `AuthService.update_profile`. Topic setup: `make pubsub`.
>
> Reuses the achievement thresholds defined in
> [`33-streak-and-activity.md`](33-streak-and-activity.md) §2 — this doc does not redefine them.
> Region/naming follow [`28-deployment-cloudbuild-cloudrun.md`](28-deployment-cloudbuild-cloudrun.md)
> (`asia-southeast1`, `nihonjung-*`). Wire conventions follow
> [`10-api-contract.md`](10-api-contract.md) (snake_case, UUIDv7).

---

## 0. Why this exists (the problem with today's approach)

Today the streak modal is driven entirely by the client: on every route change the PWA
invalidates and refetches `GET /dashboard`, compares `streak_state`, and decides locally whether
to celebrate (see [`frontend/docs/29`](../../frontend/docs/29-notification-system.md) §1 for the
interim client logic that ships *before* this system). That interim approach is fine for one
signal (streak) but does not scale:

- **Polling is wasteful and laggy** — every menu change is a DB round-trip; the popup only appears
  on the *next* navigation, not the instant the achievement is earned.
- **No server intent** — the client guesses "is this newly earned?" from state diffs; edge cases
  (multi-device, stale cache, bare login) leak false positives.
- **Single-purpose** — there is nowhere to add quota warnings, new shared-material alerts,
  "freeze about to break" nudges, or future social events without bolting more polling onto more
  endpoints.

The target is an **event-driven** system: a learning action emits a domain event; a worker
evaluates rules (thresholds, dedupe, quiet hours) and produces a **notification** that is both
**persisted** (so it survives reloads and offline) and **pushed** in real time when the client is
connected.

---

## 1. Architecture & data flow

```mermaid
flowchart TD
  A["learning action (kanji review, translator turn)"] --> B["domain service"]
  B --> C["activity_events outbox row (same DB txn)"]
  C --> D["outbox relay (publishes to Pub/Sub)"]
  D --> E["Topic nihonjung-activity-events"]
  E --> F["push subscription -> POST /internal/notifications/worker"]
  F --> G["NotificationWorker: evaluate thresholds + dedupe"]
  G --> H["notifications table (persisted, server-authoritative)"]
  G --> I["Topic nihonjung-user-notifications"]
  I --> J["fan-out: realtime + web push"]
  J --> K["WS /notifications/stream (connected client)"]
  J --> L["FCM web push (background or closed tab)"]
  H --> M["GET /notifications (catch-up on connect or reload)"]
```

Two topics, two stages — deliberately decoupled:

1. **`nihonjung-activity-events`** — raw, high-volume domain facts ("a translator turn happened",
   "a card was reviewed"). Producers are the domain services; they do **not** know about
   notifications. This is the *what happened* stream.
2. **`nihonjung-user-notifications`** — the *what to tell the user* stream, produced only by the
   `NotificationWorker` after rules pass. Delivery fan-out subscribes here.

This split means rule changes (thresholds, quiet hours, new notification types) touch only the
worker, never the producers, and the activity stream stays reusable for analytics later.

### 1.1 The transactional outbox (no lost events, no dual-write)

A service must not "write the DB row, then publish to Pub/Sub" as two independent steps — a crash
between them loses the event or double-counts it. Instead we use the **outbox pattern**: the
domain write and the event are committed in the **same Postgres transaction** (an
`activity_events` row), and a relay publishes committed rows to Pub/Sub, marking them sent.

```python
# inside the same `async with session.begin()` as the domain write
session.add(ActivityEvent(
    id=uuid7(),
    user_id=user.id,
    type="kanji.round_completed",   # or "translator.turn_completed"
    payload={"reviews": 15, "local_date": "2026-06-02"},
    occurred_at=datetime.now(UTC),
    published_at=None,              # relay flips this once on Pub/Sub
))
```

The relay (a tiny loop in the api process, or a Cloud Scheduler-triggered job) selects
`published_at IS NULL` rows, publishes them, and stamps `published_at`. At-least-once delivery →
the worker must be **idempotent** (§4).

> For our personal scale this outbox can start as a simple `SELECT … FOR UPDATE SKIP LOCKED`
> poller on a 2–5s tick inside the api container; it graduates to a dedicated Cloud Run job only
> if volume ever warrants it. The schema is the contract, not the relay's deployment shape.

---

## 2. Pub/Sub topology (GCP)

All resources `nihonjung-*` in `asia-southeast1` (ADR-012). Created by `make pubsub` (a new
Makefile target) and mirrored in Terraform/`gcloud` in `28` §2.

| Resource | Name | Purpose |
|----------|------|---------|
| Topic | `nihonjung-activity-events` | raw domain facts (outbox relay → here) |
| Topic | `nihonjung-user-notifications` | rule-approved notifications, ready to deliver |
| Subscription (push) | `nihonjung-activity-worker` | push → `POST /internal/notifications/worker` (OIDC-authed) |
| Subscription (push) | `nihonjung-notif-delivery` | push → `POST /internal/notifications/deliver` (fan-out to WS + FCM) |
| Dead-letter topic | `nihonjung-notifications-dlq` | after `max_delivery_attempts = 5` |

Design choices:

- **Push subscriptions, not pull.** Cloud Run scales to zero; a pull subscriber would need an
  always-on consumer. Push lets Pub/Sub `POST` into the existing api service (a new internal
  router), authenticated with an **OIDC token** from a dedicated invoker service account
  (`nihonjung-pubsub-invoker@…`). The internal routes verify the audience + service account and
  are never exposed to the browser.
- **Ordering keys = `user_id`.** Per-user ordering guarantees a learner's events process in
  sequence (so "turn 1" then "turn 2" can't race the threshold check). Cross-user order is
  irrelevant.
- **Message attributes** carry `event_type`, `user_id`, `schema_version` so a subscription filter
  can route without decoding the body if we later split workers per type.

---

## 3. Event payload schemas (JSON, snake_case)

All envelopes share a common header; `data` is type-specific. `schema_version` lets us evolve
payloads without breaking in-flight messages.

### 3.1 Activity event (`nihonjung-activity-events`)

```json
{
  "schema_version": 1,
  "event_id": "019e8792-5eaf-7180-ad54-817882ce9894",
  "event_type": "translator.turn_completed",
  "user_id": "019e0000-0000-7000-8000-000000000001",
  "occurred_at": "2026-06-02T09:14:22.511Z",
  "local_date": "2026-06-02",
  "data": {
    "session_id": "019e8792-5eaf-7180-ad54-817882ce9894",
    "turn_index": 2
  }
}
```

Activity `event_type` values (the producers, mapped to §1 actions):

| `event_type` | Emitted by | `data` fields |
|--------------|-----------|---------------|
| `kanji.review_logged` | SRS review handler | `card_id`, `reviews_today` |
| `kanji.round_completed` | SRS review handler when `reviews_today == session_card_count` | `reviews` |
| `translator.turn_completed` | `TranslatorService._handle_final` | `session_id`, `turn_index` |
| `speaking.session_completed` | speaking WS teardown | `session_id` |

> Producers emit the **fine-grained** fact (`review_logged`, `turn_completed`). The *threshold*
> ("round done", "≥2 turns") is decided by the worker against the authoritative tables (§4), not
> trusted from a single event — so a replayed/duplicated event can't over-count.

### 3.2 Notification (`nihonjung-user-notifications` + the `notifications` table)

```json
{
  "schema_version": 1,
  "notification_id": "019e8800-1111-7000-8000-0000000000aa",
  "user_id": "019e0000-0000-7000-8000-000000000001",
  "type": "streak.earned",
  "created_at": "2026-06-02T09:14:23.002Z",
  "dedupe_key": "streak.earned:019e0000…:2026-06-02",
  "title_key": "notif.streak.earned.title",
  "body_key": "notif.streak.earned.body",
  "data": {
    "streak": 6,
    "streak_state": "active",
    "source": "translator"
  },
  "priority": "celebrate",
  "read_at": null
}
```

- **`type`** drives client rendering (`streak.earned` → the flame celebration modal;
  `quota.audio_low` → a toast; `material.shared` → a list row).
- **`*_key` are i18n keys, not text** — the server stays language-agnostic; the PWA renders copy
  in the user's `ui_lang` (root rule: no copy on the server side of the contract). `data` carries
  the interpolation values.
- **`dedupe_key`** is the idempotency anchor (§4): `streak.earned:{user_id}:{local_date}` means a
  user can earn the streak notification **at most once per local day**, no matter how many
  qualifying events arrive.
- **`priority`**: `celebrate` (modal + push) · `info` (in-app toast, no push) · `nudge` (push
  only when disconnected, e.g. "your freeze breaks at midnight").

---

## 4. Worker: threshold + state logic (the heart)

`NotificationWorker.handle(activity_event)` runs per activity message. It is **idempotent** and
**stateful against the authoritative tables**, never against the event alone.

```text
on translator.turn_completed | kanji.review_logged for (user_id, local_date=D):
  1. Recompute the day's achievement from source-of-truth (doc 33 §2):
       kanji_done      = count(review_logs on D) >= session_card_count
       translator_done = count(usage_events WHERE operation='translator' on D)
                           >= translator_streak_min_turns
       earned_today    = kanji_done OR translator_done OR <other session goals>
  2. If not earned_today -> stop (no notification).
  3. Compute the streak via DashboardService (server-authoritative).
  4. dedupe_key = "streak.earned:{user_id}:{D}"
       INSERT INTO notifications (... dedupe_key ...) ON CONFLICT (dedupe_key) DO NOTHING
       - 0 rows affected  -> already notified today, stop (idempotent).
       - 1 row inserted   -> publish the notification to nihonjung-user-notifications.
  5. Ack the Pub/Sub message.
```

Why recompute instead of trusting the event count:

- **Idempotency for free.** At-least-once delivery means the same `turn_completed` can arrive
  twice; recomputing from `usage_events` + the unique `dedupe_key` makes double-delivery a no-op.
- **One definition of "earned".** The threshold lives in exactly one place (doc 33 §2 / the
  `distinct_activity_days` query). The worker calls the same logic the dashboard uses, so the 🔥
  on the dashboard and the notification can never disagree.

### 4.1 The `notifications` table (one table per migration — ADR/rule 11)

```python
# migrations/versions/<ts>_notifications.py — op.* builders only
op.create_table(
    "notifications",
    sa.Column("id", UUID(as_uuid=True), primary_key=True),          # UUIDv7
    sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    sa.Column("type", sa.String, nullable=False),
    sa.Column("dedupe_key", sa.String, nullable=False),
    sa.Column("title_key", sa.String, nullable=False),
    sa.Column("body_key", sa.String, nullable=False),
    sa.Column("data", JSONB, nullable=True),
    sa.Column("priority", sa.String, nullable=False, server_default="info"),
    sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
)
op.create_index("ux_notifications_dedupe", "notifications", ["dedupe_key"], unique=True)
op.create_index("ix_notifications_user_unread", "notifications", ["user_id", "read_at", "created_at"])
```

`activity_events` (the outbox) is a **separate** migration file (rule 11) with
`(published_at)` and `(user_id, occurred_at)` indexes.

### 4.2 Quiet hours / batching (forward-looking)

The worker is the right place to add: suppress `nudge` pushes during the user's local night;
collapse N `material.shared` events into one digest; rate-limit per type. None of this leaks to
producers or the client. Out of scope for v1 (streak only) but the seam exists.

---

## 5. Delivery contract (REST + WS)

Authenticated user-facing surface (browser ← api). Internal Pub/Sub push routes
(`/internal/notifications/*`) are **not** part of this contract and are OIDC-gated.

| Method | Path | Purpose |
|--------|------|---------|
| `GET` | `/notifications?after=<id>&unread=true` | catch-up list on connect/reload (paginated, newest first) |
| `POST` | `/notifications/{id}/read` | mark one read |
| `POST` | `/notifications/read_all` | mark all read |
| `WS` | `/notifications/stream` | live push of new notifications while the tab is open |
| `POST` | `/notifications/push/subscribe` | register an FCM web-push token for background delivery |

The WS frame is exactly the §3.2 notification object. On connect the client first calls
`GET /notifications?unread=true` (catch-up for anything emitted while disconnected), then keeps
the socket open for live frames — so a reconnect never misses or double-shows (the client dedupes
on `notification_id`, the server already deduped on `dedupe_key`).

```mermaid
sequenceDiagram
  participant C as PWA
  participant A as api
  participant W as NotificationWorker
  C->>A: WS connect /notifications/stream
  C->>A: GET /notifications unread=true
  A-->>C: missed notifications (catch-up)
  Note over W,A: later, user finishes a kanji round
  W->>A: publish streak.earned
  A-->>C: WS frame streak.earned
  C->>A: POST mark notification read
```

---

## 6. Phasing (incremental, low-risk)

1. **Phase 0 (shipped).** Client-side route-change evaluation of the streak with a fresh-read
   baseline so a bare login never celebrates (see
   [`frontend/docs/29`](../../frontend/docs/29-notification-system.md) §1). No backend changes
   beyond the §2 thresholds already in `dashboard_repo`.
2. **Phase 1 (shipped for sync events).** `notifications` table + `GET /notifications` +
   `POST …/read` + the WS stream + the bus, used by `user.preferences_changed` (language sync).
   `emit` runs **inline** from the producer (`AuthService.update_profile`), persists, then pushes.
   Still TODO here: persisting `streak.earned` and moving the streak decision server-side.
3. **Phase 2 (transport shipped, outbox TODO).** The two-topic / pull-subscription **fan-out**
   transport exists (`GcpPubSub`, opt-in via `PUBSUB_ENABLED`); the live WS push works today.
   Still TODO: the `activity_events` **outbox** so producers write a row instead of emitting
   inline (removes the dual-write window for high-volume events).
4. **Phase 3 (design).** FCM web push for background/closed-tab delivery; quiet hours; new types
   (`quota.audio_low`, `freeze.at_risk`, `material.shared`).

Each phase is independently shippable; the **payload schemas (§3) are stable from Phase 1** so the
client never re-learns the shape.

---

## 7. Acceptance criteria

- A learner who clears **15/15 kanji** OR **≥2 translator turns** gets exactly **one**
  `streak.earned` notification for that local day, regardless of how many events fire.
- A bare login with no qualifying activity produces **zero** notifications.
- At-least-once duplicate delivery of any activity event produces **no** duplicate notification
  (unique `dedupe_key`).
- A notification emitted while the tab was closed is delivered on next connect via
  `GET /notifications` catch-up (Phase 1+) and/or FCM (Phase 3).
- All thresholds resolve to [`33-streak-and-activity.md`](33-streak-and-activity.md) §2 — no second
  definition anywhere.

---

> See also: streak mechanic [`33-streak-and-activity.md`](33-streak-and-activity.md) ·
> translator producer [`34-voice-translator-pipeline.md`](34-voice-translator-pipeline.md) ·
> deploy/naming [`28-deployment-cloudbuild-cloudrun.md`](28-deployment-cloudbuild-cloudrun.md) ·
> API conventions [`10-api-contract.md`](10-api-contract.md) ·
> frontend delivery [`frontend/docs/29-notification-system.md`](../../frontend/docs/29-notification-system.md).

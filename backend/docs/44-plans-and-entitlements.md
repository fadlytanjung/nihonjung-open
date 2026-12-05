# backend/44 — Plans & entitlements (subscription-ready, deferred)

> **Status: forward design (SDD), DEFERRED — not built now.** We are **not** launching subscriptions
> yet; this doc exists so today's choices (roles, quotas, feature surfaces, user deactivation) don't
> paint us into a corner. It defines a thin **feature → package → price** mapping and a per-user
> **entitlement** check that can switch on later **without reshaping** the app. For now everyone is on
> an implicit "all-access" plan gated only by role + quota ([`12`](12-security-and-quota.md)).

---

## 1. Why design it now (and build it later)
- The owner wants, eventually, to **sell packages** ("Speaking pack", "Full") at prices, and to
  **deactivate** users whose subscription lapses. If we hardcode "every learner gets everything," a
  later subscription bolt-on means touching every feature.
- The cheap insurance: model **features** as named capabilities, **plans** as a set of features +
  price, and a per-user **entitlement** resolved at request time — but ship a default plan that
  grants all features, so behavior today is unchanged. Flipping the switch later = data + one guard,
  not a refactor.

> Distinction from existing controls: **role** = admin vs learner (who can administer);
> **quota** = cost ceiling (audio/tokens, [`12`](12-security-and-quota.md)); **entitlement** =
> *which product features* a user's plan includes. They compose: admin bypasses; a learner needs the
> feature entitled **and** quota remaining.

---

## 2. Model (additive, all nullable-friendly)

```sql
-- a named capability the app can gate on (seeded; stable keys)
CREATE TABLE features (
    key          text PRIMARY KEY,         -- 'speaking' | 'translator' | 'kanji' | 'lessons' | 'tutor' | 'reader'
    title_id     text, title_en text,
    created_at   timestamptz NOT NULL DEFAULT now()
);

-- a sellable package
CREATE TABLE plans (
    id           uuid PRIMARY KEY,
    code         text NOT NULL UNIQUE,      -- 'free' | 'speaking' | 'full'
    title_id     text, title_en text,
    price_cents  integer NOT NULL DEFAULT 0,
    currency     text NOT NULL DEFAULT 'IDR',
    interval     text NOT NULL DEFAULT 'month',  -- month | year | once
    is_active    boolean NOT NULL DEFAULT true,
    created_at   timestamptz NOT NULL DEFAULT now()
);

-- which features a plan includes (the "mapping" the owner asked for)
CREATE TABLE plan_features (
    plan_id      uuid NOT NULL REFERENCES plans(id) ON DELETE CASCADE,
    feature_key  text NOT NULL REFERENCES features(key) ON DELETE CASCADE,
    PRIMARY KEY (plan_id, feature_key)
);

-- a user's current plan (subscription). Absent → the default all-access plan.
CREATE TABLE subscriptions (
    user_id      uuid PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    plan_id      uuid NOT NULL REFERENCES plans(id),
    status       text NOT NULL DEFAULT 'active',   -- active | past_due | canceled
    current_period_end timestamptz,
    provider     text, provider_ref text,          -- payment provider linkage (later)
    updated_at   timestamptz NOT NULL DEFAULT now()
);
```

- **Deactivation** reuses the existing `users.is_active` (already in the schema) — set `false` to block
  login/refresh entirely (hard off-switch, e.g. abuse). A lapsed *subscription* is softer: `status`
  flips and entitlements shrink to the `free` plan, **without** deactivating the account.

---

## 3. Resolution (the one guard added later)
```python
# entitlements_service.feature_enabled(user) -> set[str]
#  admin            → all features (bypass)
#  no subscription  → DEFAULT_PLAN (today: all-access)
#  active sub       → that plan's features
#  past_due/canceled→ FREE_PLAN features
```
- A future `require_feature("speaking")` dependency (mirrors `require_role`/quota) returns
  `403 feature_not_in_plan` when a learner's plan lacks it; the client hides/locks that surface.
- **Today:** `DEFAULT_PLAN = full` (all features) and no `require_feature` is wired, so nothing
  changes. Turning on subscriptions = seed real plans + attach `require_feature` to metered feature
  routers + a billing webhook to set `subscriptions`.

---

## 4. Admin surface (when enabled)
The Admin Console ([FE 34](../../frontend/docs/34-admin-console.md)) gets a **Paket** section: CRUD
plans, toggle `plan_features` (the feature×package matrix), set prices, and assign/observe a user's
subscription + `is_active`. All admin-guarded + audited ([`12`](12-security-and-quota.md) §4b).

---

## 5. What we do NOW (so this stays cheap)
- Keep **feature surfaces named** (the `features.key` set already maps to our routers: speaking,
  translator, kanji, lessons, tutor, reader) — just a list in code, no gating.
- Keep **deactivation** working via `users.is_active` (admin can deactivate now — useful regardless
  of subscriptions).
- **Do not** build plans/subscriptions/billing tables until subscriptions are a real goal; this doc
  is the blueprint when that day comes.

## 6. Acceptance criteria (when built)
- Admin can define a plan, map features, set price; assign a user to it. (`test_plan_crud`)
- A learner on a plan lacking `speaking` gets `403 feature_not_in_plan`; admin bypasses. (`test_require_feature`)
- `past_due`/`canceled` → entitlements fall back to `free`; account stays active. (`test_sub_downgrade`)
- `is_active=false` blocks login/refresh entirely. (`test_deactivate_blocks_auth`)

> Related: roles/quota/RBAC [`12`](12-security-and-quota.md) · admin console [FE 34](../../frontend/docs/34-admin-console.md)
> · usage/cost [`15`](15-rest-library-admin-dashboard.md).

# frontend/19 — Feature: Admin (Cost & Quota)

> **Update (2026-06):** this panel is now the **Ringkasan (Overview)** section of the desktop
> **Admin Console** ([`34-admin-console.md`](34-admin-console.md)), not a standalone mobile screen.
> The cost gauge + usage table + quota editor specs below are unchanged and reused there; routing,
> layout, and security move to doc 34. Role term is **`learner`** (renamed from `tester`).

> The owner-only panel (F13 admin view): per-user usage + estimated spend vs the `$200`
> ceiling, and per-user quota editing. Consumes `/admin/usage` + `/admin/users/:id/quota`
> ([`backend/docs/15-rest-library-admin-dashboard.md`](../../backend/docs/15-rest-library-admin-dashboard.md)).
> Route `/admin` is behind `RequireRole role="admin"` ([`07-auth-and-session.md`](07-auth-and-session.md)).
> Wireframe: [`26-wireframes-and-ux-flows.md`](26-wireframes-and-ux-flows.md) §8.

---

## 1. Screen

```text
┌──────────────────────────────┐
│  Admin · this month   $71/200 │
├──────────────────────────────┤
│  ▓▓▓▓▓▓▓░░░░░░  36% of cap    │   spend gauge (warns toward 100%)
│  user        audio  tok   $   │
│  ──────────────────────────  │
│  you (admin) 9.0h  1.2M  7.8  │
│  learner_a    2.1h  210k  1.9  │
│    └ [ edit quota ]           │   opens sheet
│  learner_b    0.4h   44k  0.5  │
│  ──────────────────────────  │
│  Σ est. spend         $71.2   │
└──────────────────────────────┘
```

---

## 2. Slice

```
features/admin/
├── AdminPage.tsx
├── components/
│   ├── SpendGauge.tsx          # total vs ceiling, color by %
│   ├── UsageTable.tsx          # per-user audio/tokens/$ + edit
│   └── QuotaEditorSheet.tsx    # edit daily audio/token, monthly, enabled
└── hooks/
│   ├── useAdminUsage.ts        # GET /admin/usage?from=&to=
│   └── usePatchQuota.ts        # PATCH /admin/users/:id/quota
```

---

## 3. Usage + quota editor

```tsx
// features/admin/components/QuotaEditorSheet.tsx
import { useForm } from "react-hook-form";
import { usePatchQuota } from "../hooks/usePatchQuota";
import { Button3D } from "@/shared/ui/Button3D";

export function QuotaEditorSheet({ user, onClose }: { user: UsageRow; onClose: () => void }) {
  const patch = usePatchQuota();
  const { register, handleSubmit } = useForm({ defaultValues: user.quota });
  const save = handleSubmit(async (v) => { await patch.mutateAsync({ userId: user.userId, ...v }); onClose(); });
  return (
    <Sheet title={`Quota · ${user.email}`}>
      <label>Daily audio (min) <input type="number" {...register("dailyAudioMin")} /></label>
      <label>Daily tokens     <input type="number" {...register("dailyTokenLimit")} /></label>
      <label>Monthly audio (min) <input type="number" {...register("monthlyAudioMin")} /></label>
      <label><input type="checkbox" {...register("enabled")} /> Enforce quota (off = bypass)</label>
      <Button3D className="w-full" onClick={save} loading={patch.isPending}>Save</Button3D>
    </Sheet>
  );
}
```

- **Optimistic, authoritative-on-confirm:** the table refetches `/admin/usage` after a patch;
  lowering a quota takes effect on the target's next metered call (server-enforced).
- Minutes in the UI ↔ seconds on the wire (mapped in the hook). `enabled=false` = bypass
  (admin), clearly labeled.

---

## 4. Spend gauge
`SpendGauge` shows `totals.est_cost_usd` vs `ceiling_usd` (200), color `success`→`warning`→
`error` as it approaches the cap; mirrors the GCP budget alerts
([`backend/docs/29-observability-and-cost.md`](../../backend/docs/29-observability-and-cost.md)).
Date range defaults to month-to-date; selectable.

## 5. Guard & errors
Tester hitting `/admin` → redirected home (route guard); the admin tab only renders for
`role==='admin'` ([`08-routing-and-navigation.md`](08-routing-and-navigation.md)). `403` from the
API (defense in depth) → friendly "admins only".

## 6. Acceptance criteria (F13, story 5-2)
| AC | Test |
|----|------|
| Per-user month-to-date usage + spend vs ceiling | `UsageTable.test`, e2e |
| Lower a quota → persists, enforced next call | `usePatchQuota.test` |
| Tester cannot reach /admin | `RequireRole.test` |

## 7. Open questions / to verify
- CSV export of usage (nice-to-have).
- Per-user usage sparkline over the range.

> Learner counterpart: [`18-feature-dashboard.md`](18-feature-dashboard.md).

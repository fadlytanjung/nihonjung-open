# backend/15 — REST: Library, Admin & Dashboard

> Handlers for ingestion uploads, the source library, the admin cost/quota panel, and the
> learner dashboard (contract [`10-api-contract.md`](10-api-contract.md) §8). Library uploads +
> admin routes are **`admin`-guarded**; `/dashboard` is per-user. Upload **triggers the
> ingest Job** ([`18-ingestion-overview-and-job.md`](18-ingestion-overview-and-job.md)) — never
> ingests inline.

> **Implementation note (2026-06):** Upload/list live in **`app/routers/ingest.py`**
> (`POST /ingest/upload`, `GET /ingest/sources`) — not `library.py`. Content studio + staged
> uploads live in **`app/routers/admin_content.py`**. **`GET /admin/usage`** and
> **`PATCH /admin/users/:id/quota`** are **not implemented** yet (admin sees own breakdown on
> `GET /me` when `role=admin`). User/allowlist CRUD routes below are **spec-only**.

---

## 1. Library (admin) — upload kicks the Job

```python
# app/routers/ingest.py   (upload/list — NOT library.py in the current tree)
import hashlib
from fastapi import APIRouter, Depends, UploadFile, File
from app.core.deps import SessionDep, get_providers
from app.core.deps import require_role
from app.schemas.library import SourceOut
from app.schemas.common import Page

router = APIRouter(tags=["library"])

@router.post("/library/uploads", status_code=202, response_model=SourceOut,
             dependencies=[Depends(require_role("admin"))])
async def upload(session: SessionDep, file: UploadFile = File(...), providers=Depends(get_providers),
                 user=Depends(require_role("admin"))):
    raw = await file.read()
    file_hash = hashlib.sha256(raw).hexdigest()
    repo = SourceRepo(session)
    existing = await repo.by_hash(user.id, file_hash)
    if existing:                                          # idempotent: identical bytes → no-op
        return SourceOut.model_validate(existing)
    gcs_path = await providers.storage.upload(f"raw/{file_hash}/{file.filename}", raw,
                                              content_type=file.content_type)
    src = await repo.create(owner_id=user.id, file_name=file.filename, file_hash=file_hash,
                            mime_type=file.content_type, gcs_path=gcs_path, status="pending")
    await session.commit()
    await trigger_ingest_job(src.id)                      # Cloud Run Jobs Admin API (runtime SA)
    return SourceOut.model_validate(src)

@router.get("/library/sources", response_model=Page[SourceOut],
            dependencies=[Depends(require_role("admin"))])
async def list_sources(session: SessionDep, limit: int = 20, cursor: str | None = None):
    return await SourceRepo(session).list_page(limit=limit, cursor=cursor)
```

`trigger_ingest_job` calls the Cloud Run Jobs API (`run.jobs.run`) with
`args=["-m","app.jobs.ingest","--source-id",str(src.id)]` using the runtime SA
([`28-deployment-cloudbuild-cloudrun.md`](28-deployment-cloudbuild-cloudrun.md) §6). Upload size
+ mime are validated (PDF/PPTX/image); oversized → `422`.

---

## 2. Admin — usage & quota

> **NOT IMPLEMENTED:** `GET /admin/usage` and `PATCH /admin/users/{id}/quota` are spec-only today.
> Admin cost overview in [FE 34](../../frontend/docs/34-admin-console.md) §Ringkasan is deferred;
> per-operation breakdown is available on **`GET /me`** for admins (`quota.breakdown`).

```python
# app/routers/admin.py   (planned — not wired)
from fastapi import APIRouter, Depends
from datetime import date
from app.core.deps import SessionDep, require_role
from app.schemas.admin import AdminUsageOut, QuotaPatchIn
from app.schemas.user import QuotaView

router = APIRouter(tags=["admin"], dependencies=[Depends(require_role("admin"))])

@router.get("/admin/usage", response_model=AdminUsageOut)
async def usage(session: SessionDep, from_: date | None = None, to: date | None = None):
    return await AdminService(session).usage(from_, to)   # aggregates usage_daily per user + est_cost

@router.patch("/admin/users/{user_id}/quota", response_model=QuotaView)
async def patch_quota(user_id: str, body: QuotaPatchIn, session: SessionDep):
    q = await AdminService(session).update_quota(user_id, body)  # only provided fields change
    await session.commit()
    return q
```

- **`/admin/usage`** sums `usage_daily` over the range, joins users, returns per-user audio/
  tokens/`est_cost_usd` + a project total vs the `$200` ceiling — feeds the cost panel.
- **`/admin/users/:id/quota`** patches any subset; lowering a quota takes effect on the
  target's next metered call. `enabled=false` bypasses caps (admin).

---

## 2b. Admin CRUD (users, allowlist, sources) + staged upload

All `admin`-guarded ([`12`](12-security-and-quota.md) §4b), all mutations **audit-logged**.

```python
# users
GET    /admin/users                        # list + role + quota + is_active + last_login
PATCH  /admin/users/{id}                    # display_name, role (learner|admin), ui_lang
POST   /admin/users/{id}/deactivate         # is_active=false → blocks login/refresh (soft delete)
POST   /admin/users/{id}/reactivate         # is_active=true
DELETE /admin/users/{id}                    # hard delete (cascades); rarely used (prefer deactivate)
# allowlist
GET    /admin/allowlist  ·  POST /admin/allowlist {email, role}  ·  DELETE /admin/allowlist/{email}
# sources / chapters
GET    /admin/sources  ·  DELETE /admin/sources/{id}            # delete → chunks cascade (FK) + supersede rows
POST   /admin/sources/{id}/reingest                             # re-run the Job (idempotent)
# staged upload + slicing (doc 18 §7)
POST   /admin/uploads                       # store file once → {upload_id, page_count}
POST   /admin/uploads/{id}/process          # {slices:[{page_from,page_to,chapter_no,title_id,level,lang,visibility}]} | {reference:true}
```

- **Deactivate, not delete** is the default off-switch (reuses `users.is_active`; foundation for
  subscription lapse, [`44`](44-plans-and-entitlements.md)). `is_active=false` ⇒ `/auth/refresh` and
  login refuse, existing access token dies at its short TTL.
- `DELETE /admin/users/{id}` cascades (cards, attempts, feedback, usage) — destructive; gated +
  audited; UI requires a typed confirm.
- Exercise-bank CRUD (chapters/exercises/audio + report validation) lives in the content-studio
  routes ([`38`](38-learning-content-model.md)/[`41`](41-content-review-and-improvement.md)).

### 2c. Admin Content Studio (implemented — `app/routers/admin_content.py`)

| Route group | Key endpoints |
|-------------|---------------|
| Chapters | `POST/GET /admin/chapters`, `GET …/{id}`, `publish`/`unpublish`, `autofill-title-en` |
| Generate | `POST …/generate` (sync 200), `GET …/runs`, `GET /admin/generation-runs/{id}` |
| Evidence | `POST …/backfill-evidence`, `GET /admin/exercises/{id}/evidence` |
| Exercises | `GET …/exercises` (offset pagination + `total`) |
| Improve | `POST …/improve`, `GET …/revisions`, `POST …/revisions/{id}/approve\|reject` |
| Feedback | `GET /admin/feedback`, `POST …/validate`, `POST …/resolve` |
| Uploads | `POST/GET /admin/uploads`, `POST …/process` |
| Sources | `GET /admin/sources`, `reingest`, `signed-url`, `POST …/payload` |
| Material | `GET …/material` (merged markdown preview) |

FE: [`frontend/docs/33-admin-content-studio.md`](../../frontend/docs/33-admin-content-studio.md),
[`34-admin-console.md`](../../frontend/docs/34-admin-console.md).

---
The aggregate behind the cost panel ([FE 34](../../frontend/docs/34-admin-console.md) §4.1), filterable
by date range + user (defaults: current month, all users):
```sql
WITH date_filter AS (
  SELECT COALESCE(:start, date_trunc('month', current_date)::date) AS start_bound,
         COALESCE(:end,   current_date)                            AS end_bound)
SELECT u.id AS user_id, u.display_name, u.email,
       SUM(ud.audio_seconds_used)  AS total_audio_seconds,
       SUM(ud.input_tokens_used)   AS total_input_tokens,
       SUM(ud.output_tokens_used)  AS total_output_tokens,
       ROUND(SUM(ud.est_cost_usd)::numeric, 4) AS total_spend_usd
FROM usage_daily ud
JOIN users u ON u.id = ud.user_id
CROSS JOIN date_filter df
WHERE ud.day BETWEEN df.start_bound AND df.end_bound
  AND (:user_id IS NULL OR u.id = :user_id::uuid)
GROUP BY u.id, u.display_name, u.email
ORDER BY total_spend_usd DESC;
```

---

## 3. Dashboard (learner)

```python
# app/routers/dashboard.py
@router.get("/dashboard")
async def dashboard(user: CurrentUserDep, session: SessionDep):
    return await DashboardService(session).for_user(user.id)
```

Returns: `due_today`, `reviewed_today`, `retention_pct`, `kanji_known/total`,
`grammar_mastered`, `voice_minutes_week`, `error_themes[]`, **plus the gamification fields**
`xp`, `streak`, `rank`, `daily_goal` (added for the playful UI,
[`frontend/docs/25-motion-and-gamification.md`](../../frontend/docs/25-motion-and-gamification.md) §5).
Derived from `cards`/`review_logs`/`sessions` aggregates (indexed reads).

**Streak** is computed from a **union of qualifying activities** (kanji/grammar reviews +
speaking/tutor/translator sessions), in the learner's local day, with a one-day grace — the full
rules, timezone handling, and ACs live in [`33-streak-and-activity.md`](33-streak-and-activity.md).
Sketch:

```python
# DashboardService — streak over distinct local-day activities (review_logs ∪ sessions)
async def _streak(self, uid) -> int:
    tz = await self._user_tz(uid)
    days = await self.repo.distinct_activity_days(uid, tz)   # ordered desc, unique local dates
    if not days or days[0] not in (datetime.now(tz).date(), datetime.now(tz).date() - timedelta(days=1)):
        return 0
    streak, cursor = 0, days[0]
    for d in days:
        if d == cursor: streak += 1; cursor -= timedelta(days=1)
        elif d < cursor: break
    return streak
```

---

## 4. Guards & errors
- Library + admin routes: `require_role("admin")` (router-level dependency) → `403 forbidden_role`
  for learners.
- `/dashboard`: any authenticated user (own data only).
- Upload of a duplicate hash → `202` with the existing source (idempotent), not an error.

## 5. Acceptance criteria (F11/F13, stories 0-3, 5-1, 5-2)
| AC | Test |
|----|------|
| Upload registers source + triggers job; re-upload idempotent | `test_upload_triggers_job`, `test_upload_dupe` |
| Learner blocked from library/admin | `test_admin_role_guard` |
| Admin usage aggregates + total vs ceiling | `test_admin_usage` |
| Quota patch applies subset | `test_quota_patch` |
| Dashboard returns progress + xp/streak/rank | `test_dashboard_shape` |

> Backend REST surface complete. Remaining backend: [`29-observability-and-cost.md`](29-observability-and-cost.md),
> [`30-testing.md`](30-testing.md).

# backend/33 — Streak & daily activity (how the 🔥 is earned)

> Defines the **streak** mechanic precisely: what counts as a "study day", how the server
> computes the count, the freeze grace, and the API surface. Streak is **server-authoritative**
> (like FSRS and quota) — the client only renders `dashboard.streak`. Gamification framing:
> [`frontend/docs/25-motion-and-gamification.md`](../../frontend/docs/25-motion-and-gamification.md) §5
> · dashboard shape: [`15-rest-library-admin-dashboard.md`](15-rest-library-admin-dashboard.md) §3
> · TopBar display: [`frontend/docs/18-feature-dashboard.md`](../../frontend/docs/18-feature-dashboard.md) §5.

---

## 1. What a streak is (one sentence)

> **Streak = the number of consecutive days, up to today (with a one-day grace), on which the
> learner did at least one qualifying learning activity** — measured in the learner's local day.

Streak is about **showing up**, not about score. It is independent of XP: a day with zero XP
but one translator lookup still keeps the flame alive. The 🔥 is the "don't break the chain"
loop; XP/級 ranks are the separate progression loop ([`25`](../../frontend/docs/25-motion-and-gamification.md) §5).

---

## 2. What counts as a qualifying activity — the **daily-achievement threshold**

A day counts only once the learner clears a **real goal** for that activity — not on the first
incidental token/second of usage. "Showing up" means *finishing something*, so a single tapped
card or one half-spoken translator turn does **not** light the flame:

| Activity | Threshold to qualify | Source row | Grants XP? |
|----------|---------------------|-----------|-----------|
| **Kanji review** | **one full round** = `settings.session_card_count` (15/15) reviews that day | `review_logs` | yes |
| **Lessons** | **complete a lesson part** (a finished `study_sessions` row, `kind='lesson'`) | `study_sessions` | yes |
| **Speaking** | complete a voice turn/session | `sessions` (mode `speaking`) | yes |
| **Tutor / learning** | a grounded tutor exchange | `sessions` (mode `tutor`) | yes |
| **Translator** | **≥ `settings.translator_streak_min_turns` (2) translated turns** that day | `usage_events` (`operation = 'translator'`, one row/turn) | **no** (utility) |

Key decisions:

- **Translator counts for the streak even though it earns no XP** — it's still daily engagement
  with Japanese. So the rule is: *streak activity ≠ XP activity*.
- **Thresholds, not first-touch.** Earlier this was "any single review / session / metered token
  lit the day". That made the 🔥 trivially easy (one explain call = a streak day) and made the
  celebration fire on a bare app open. We now require a finished unit of work: a kanji **round**
  (`count(review_logs) >= session_card_count`) or **≥2** translator turns
  (`count(usage_events WHERE operation='translator') >= translator_streak_min_turns`). Speaking
  and tutor keep their per-session granularity (their own round logic lives in those features).
- Purely passive navigation (opening a screen, replaying audio) never keeps a streak — there must
  be a logged learning action that meets the threshold.

The translator turn count comes from `usage_events` (one token row per translated turn) rather
than the `sessions` row, so we can threshold turns without adding a per-session counter; the
`sessions` row is still written (audio metering, history) but is **excluded** from the streak
union for `mode = 'translator'` (it's the turn count that gates the day, not session existence).

> The achievement thresholds defined here are the single source of truth reused by the
> **notification system** ([`35-notification-system.md`](35-notification-system.md)) to decide when
> to emit a `streak.earned` event.

---

## 3. The "day" — local boundary

A streak day is a **calendar date in the learner's timezone**, not UTC. A review at 23:30
WIB (UTC+7) and one at 00:30 WIB are two different streak days even though they are ~1h apart in
UTC. Resolution order for the timezone:

1. `users.timezone` (IANA, e.g. `Asia/Jakarta`) when we store it,
2. else the project default `settings.default_timezone` (region is `asia-southeast1`; default
   `Asia/Singapore` / UTC+8, close enough for the current allowlist),
3. all comparisons convert `reviewed_at` / `started_at` to that tz, then take `.date()`.

> Until `users.timezone` exists, document the default explicitly so the streak boundary is
> predictable; do **not** silently use server UTC (it shifts the cutoff for SG/ID users).

---

## 4. Freeze grace (one day)

The most recent activity day may be **today or yesterday** and still continue the streak — a
single missed day is forgiven so a busy day at the end doesn't reset the chain to zero. A gap of
**two or more** days breaks it. This matches the gentle-tone guardrail: a missed day shows a soft
"let's restart 🔥", never "you lost your streak!" ([`25`](../../frontend/docs/25-motion-and-gamification.md) §5).

| Last activity day | Streak today |
|-------------------|--------------|
| today | continues, includes today |
| yesterday | continues (grace), flame "at risk" hint in UI |
| 2+ days ago | broken → recomputed from the next activity |

---

## 5. Server computation

A **unified activity-day** query unions the qualifying sources, each projected to the learner's
local date and **thresholded** per §2 (kanji round / ≥2 translator turns), so only days that
cleared a daily achievement are returned:

```python
# app/repositories/dashboard_repo.py
async def distinct_activity_days(
    self, uid: uuid.UUID, tz_name: str, *, kanji_round: int, translator_min_turns: int
) -> list[date]:
    """Distinct local-calendar days that cleared a daily achievement, newest first."""
    # -- kanji: only days with a full round of reviews
    # SELECT d FROM (SELECT (reviewed_at AT TIME ZONE :tz)::date d, count(*) n
    #                  FROM review_logs WHERE user_id=:uid GROUP BY d) r WHERE r.n >= :round
    # UNION
    # -- lessons: a finished lesson PART (study_sessions kind=lesson, completed_at set)
    # SELECT DISTINCT (completed_at AT TIME ZONE :tz)::date FROM study_sessions
    #   WHERE user_id=:uid AND kind='lesson' AND completed_at IS NOT NULL
    # UNION
    # -- translator: only days with >= N translated turns (one usage_events row per turn)
    # SELECT d FROM (SELECT (created_at AT TIME ZONE :tz)::date d, count(*) n
    #                  FROM usage_events WHERE user_id=:uid AND operation='translator'
    #                 GROUP BY d) t WHERE t.n >= :tturns
    # UNION
    # -- speaking/tutor still count per-session (translator excluded — gated above)
    # SELECT DISTINCT (started_at AT TIME ZONE :tz)::date FROM sessions
    #   WHERE user_id=:uid AND mode <> 'translator'
    # ORDER BY 1 DESC
    ...
```

The service passes the thresholds from settings
(`session_card_count`, `translator_streak_min_turns`):

```python
days = await self.repo.distinct_activity_days(
    uid, tz_name,
    kanji_round=self.settings.session_card_count,
    translator_min_turns=self.settings.translator_streak_min_turns,
)
```

```python
# app/services/dashboard_service.py
async def _streak(self, uid: uuid.UUID) -> int:
    tz = await self._user_tz(uid)                       # users.timezone or default
    days = await self.repo.distinct_activity_days(uid, tz)   # ordered desc, unique
    if not days:
        return 0
    today = datetime.now(tz).date()
    # grace: chain may start at today OR yesterday
    if days[0] not in (today, today - timedelta(days=1)):
        return 0
    streak, cursor = 0, days[0]
    for d in days:
        if d == cursor:
            streak += 1
            cursor -= timedelta(days=1)
        elif d < cursor:
            break          # a gap → stop
    return streak
```

### 5.1 SQL variant (gaps-and-islands) — for analytics / verification
The Python walk above is the live path; for an **admin/analytics history** (or to verify a streak),
the same logic is a one-query *gaps-and-islands* over the distinct activity days — consecutive days
share `date - ROW_NUMBER()`:
```sql
WITH activity_days AS (   -- the product definition: union of qualifying local-day activities
  SELECT DISTINCT (reviewed_at AT TIME ZONE :tz)::date AS d
    FROM review_logs WHERE user_id = :uid
  UNION
  SELECT DISTINCT (started_at  AT TIME ZONE :tz)::date
    FROM sessions   WHERE user_id = :uid AND ended_at IS NOT NULL
),
grouped AS (
  SELECT d, d - (ROW_NUMBER() OVER (ORDER BY d))::int AS grp FROM activity_days
)
SELECT d AS date, ROW_NUMBER() OVER (PARTITION BY grp ORDER BY d) AS running_streak
FROM grouped ORDER BY d DESC;          -- top row's running_streak (if d = today/yesterday) = current streak
```
> **Definition note:** the *product* streak is **learning activity** (reviews ∪ sessions, §2), **not**
> raw cost usage. An **admin usage-streak** (days with any token/audio spend) is the same gaps-and-
> islands query but sourced from `usage_daily`/`usage_events` — useful for the cost dashboard
> ([`15`](15-rest-library-admin-dashboard.md)), distinct from what the learner sees.

Notes:
- `days` must be **distinct dates** (a day with 30 reviews counts once).
- Reads are indexed: `ix_review_logs_user_time (user_id, reviewed_at)` and
  `ix_sessions_user_time (user_id, started_at)` already serve the date projection.
- Cache the result with the rest of `/dashboard` (short TTL) — streak only changes when a new
  local day's first activity lands.

---

## 6. API surface

No new endpoint. `GET /dashboard` already returns `streak` (and `xp`, `rank`, `daily_goal`),
[`15`](15-rest-library-admin-dashboard.md) §3. Add (optional, additive) for the UI hint:

```jsonc
// /dashboard (additive)
{ "streak": 12,
  "streak_state": "active|at_risk|broken",   // at_risk = last activity was yesterday, none today
  "streak_best": 31 }                         // personal best, for a gentle nudge
```

`streak_state` lets the TopBar flame show an "at risk" pulse when today has no activity yet.

---

## 7. Frontend display (flame vs lightning)

The two TopBar glyphs are **different mechanics** — document so they're not conflated:

| Glyph | Meaning | Source |
|-------|---------|--------|
| 🔥 **Flame** | **streak** — consecutive study days (this doc) | `dashboard.streak` |
| ⚡ **Lightning (genki 元気)** | **energy** — *remaining* daily audio quota, reframed as a battery | `/me` quota (`daily_audio_limit_seconds − used_today`) |

So the lightning is **not** a streak/XP signal; it drains as the learner uses voice/translator
and refills at the daily quota reset. Tapping 🔥 shows a small calendar + the freeze-grace note;
milestones (7 / 30 / 100) fire ember confetti once ([`18`](../../frontend/docs/18-feature-dashboard.md) §5).

---

## 8. Acceptance criteria

| AC | Test |
|----|------|
| One review today → streak ≥ 1 | `test_streak_single_day` |
| Reviews on 3 consecutive local days → streak 3 | `test_streak_consecutive` |
| Activity yesterday, none today → streak continues (grace), `streak_state=at_risk` | `test_streak_grace` |
| 2-day gap → streak resets | `test_streak_break` |
| A **translator** `sessions` row (no XP) keeps the streak | `test_streak_translator_counts` |
| Day boundary uses the user tz, not UTC | `test_streak_timezone` |
| 30 reviews in one day count as one streak day | `test_streak_dedupes_day` |

---

## 9. Open questions / to verify

- Store `users.timezone` (from the browser on login) vs the project default — needed for correct
  cutoffs once testers span timezones.
- Whether a **streak freeze item** (earned/bought) extends the 1-day grace — out of scope for v1.
- Whether tutor "learning" should require a minimum exchange length to count (anti-gaming).

> Related: [`15`](15-rest-library-admin-dashboard.md) (dashboard endpoint),
> [`24-srs-fsrs-service.md`](24-srs-fsrs-service.md) (`review_logs`),
> [`frontend/docs/25-motion-and-gamification.md`](../../frontend/docs/25-motion-and-gamification.md) (gamification),
> [`frontend/docs/18-feature-dashboard.md`](../../frontend/docs/18-feature-dashboard.md) (TopBar).

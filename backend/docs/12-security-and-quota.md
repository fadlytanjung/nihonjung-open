# 05 — Security, Auth & Quota

> Implements the backbone features **F9 (Google login + allowlist)** and **F10 (per-user
> quotas)**, plus ADR-004 (voice proxy) and ADR-007 (Supabase Auth default). This is the
> main defense against unwanted access and runaway cost.

---

## 1. Threat model (what we defend against)

| Threat | Vector | Control |
|--------|--------|---------|
| Unauthorized access | random Google account signs in | **email allowlist** gate; default-deny |
| Budget exhaustion by learners | spamming voice/LLM | **server-side per-user quotas**, metered audio, budget alerts |
| Key leakage | keys in browser bundle | keys only in Cloud Run via **Secret Manager**; **voice proxied** |
| Cross-tenant data leak | learner reads another's private upload | `owner_id`+`visibility` filter on **every** vector search/scroll (`chunks`) |
| Token theft / replay | stolen JWT | short access TTL + rotating refresh + revocation list |
| CSRF on cookie auth | forged form post | `SameSite=Lax/Strict` cookies + CSRF token on state-changing routes (if cookie mode) |
| Prompt injection via materials | malicious content in a PDF | grounding contract + output is non-executable; no tool-calling from corpus text |
| DoS | flood of requests | Cloud Run max-instances cap + per-user quotas + global soft daily ceiling |

Out of scope for MVP: full pentest, WAF, SOC2. Invite-only + small user count keeps the
surface tiny.

---

## 2. Authentication flow (Google OAuth → session)

```mermaid
sequenceDiagram
    participant PWA
    participant API as api /auth
    participant G as Google OAuth
    participant DB as Postgres
    PWA->>API: GET /auth/login?redirect=/speaking
    API-->>PWA: 302 to Google consent (state, PKCE)
    PWA->>G: consent
    G-->>API: GET /auth/callback?code&state
    API->>G: exchange code → id_token (verify aud, iss, exp, nonce)
    API->>DB: SELECT allowed_emails WHERE email = id_token.email
    alt not allowlisted
        API-->>PWA: 302 /request-access (no session)
    else allowlisted
        API->>DB: upsert users (role default learner) + ensure quotas row
        API->>API: issue access JWT (15-60m) + refresh token (rotating)
        API-->>PWA: deliver tokens (see §3) + 302 redirect target
    end
```

- **Verify** `id_token`: signature (Google JWKS), `aud` = our client id, `iss`, `exp`,
  and the `state`/`nonce`/PKCE values we set.
- **Provisioning:** first allowlisted login creates the `users` row (`role` from
  `admin_emails` else `learner`) and a `quotas` row from defaults.
- **Supabase variant (ADR-007):** Supabase Auth's Google provider performs the OAuth dance
  and issues its JWT; our `/auth/callback` validates it, then layers our allowlist/role/
  quota on top. The `AuthService` interface hides which path is used.

---

## 3. Token strategy & delivery

| Token | Lifetime | Storage | Contents |
|-------|----------|---------|----------|
| **access** | 15–60 min | in-memory (PWA) | `sub=user_id`, `role`, `ui_lang`, `exp`, `iat`, `jti` |
| **refresh** | 30 days, **rotating** | `HttpOnly; Secure; SameSite=Strict` cookie | opaque id → server record |

**Decision (delivery):** use **refresh-cookie + in-memory access token**. The browser
holds the access token only in memory (lost on reload → silently re-minted via
`/auth/refresh` using the cookie). This avoids `localStorage` XSS exposure of long-lived
creds. WebSocket auth: client passes the current access token in the `start` frame (not a
query string, to keep it out of logs).

- **Rotation:** each `/auth/refresh` issues a new refresh id and revokes the old; reuse of
  a revoked id ⇒ revoke the whole family (token-theft signal).
- **Revocation:** `revoked_tokens(jti)` / refresh-family table checked on refresh.
- **JWT signing:** HS256 with `JWT_SECRET` (≥32 bytes) for MVP; document a path to RS256 if
  we add more services.

---

## 4. Authorization

### Roles
| Role | Capabilities |
|------|--------------|
| `admin` (owner) | everything: all learner features **plus** the desktop Admin Console — ingestion, content generation/review, report validation, usage/quota, allowlist; high/unbounded quotas |
| `learner` | study features, read **shared** corpus, capped quotas; **no** ingestion/generation/admin |

> Role term is **`learner`** (renamed from `tester`, 2026-06). One `admin` account uses both the
> mobile learner app and the Admin Console ([FE 34](../../frontend/docs/34-admin-console.md)).

### Enforcement points
```mermaid
flowchart LR
    JWT[verify JWT] --> ROLE{role check<br/>route guard}
    ROLE --> OWN{ownership/visibility<br/>filter}
    OWN --> H[handler]
```

- **Route guards:** FastAPI dependency `require_role("admin")` on admin/ingest routes.
- **Ownership/visibility:** every vector search/scroll **must** include
  `visibility = 'shared' OR owner_id = <caller>` (ADR-009, `vector_repo._tenant`). Other content
  reads filter the same way. This is enforced centrally in the retrieval/repository layer,
  never left to the caller.

---

## 4b. ADMIN — RBAC, web hardening & the role rename

> The Admin Console ([FE 34](../../frontend/docs/34-admin-console.md)) is the same PWA/account as the
> learner app. **Client gating is UX; the server is the boundary.** This section is the canonical list
> of admin-side controls.

### 4b.1 Server is the boundary (RBAC)
- **`require_role("admin")` on EVERY** admin/ingestion/generation/validation/improve/quota/allowlist
  route — i.e. all of `/ingest/*`, `/admin/*`, `/admin/chapters/*`, `/admin/exercises/*`,
  `/admin/feedback/*`, `/admin/generation-runs/*`. A `learner`/anonymous/hand-edited client → **403**.
  Never depend on the client hiding a button.
- **No admin-only fields in learner responses:** `grading`, `evidence_chunk_ids`, other users' usage,
  raw report rows are returned **only** by admin endpoints (learner DTOs omit them,
  [`38`](38-learning-content-model.md) §6).
- **Audit log:** every admin **mutation** writes an audit row (actor `user_id`, action, target id,
  params summary, ts). `generation_runs` already audits generation; add a light `admin_audit` for
  ingest/validate/edit/improve/quota/allowlist. Surfaced read-only in the console Overview.

### 4b.2 Untrusted content rendering (XSS)
Ingested (`md`/`table_html`) and LLM/learner-authored content (exercises, explanations, reports) is
**untrusted**:
- The **client never** `dangerouslySetInnerHTML`s it raw — render markdown with raw-HTML disabled, or
  DOMPurify-allowlist, or (preferred) render tables structurally from `blocks[]` data
  ([FE 34](../../frontend/docs/34-admin-console.md) §3.3, [`40`](40-content-merge-back-and-chapter-read.md)).
- The API **may** offer a sanitized `table_html` variant for display, but keeps the **raw** in storage
  (the generator needs it). Storage raw + sanitize-at-render is the rule.

### 4b.3 Headers / transport (the API sets these; Firebase mirrors for static)
- **CSP:** `default-src 'self'; script-src 'self'; object-src 'none'; base-uri 'none';
  frame-ancestors 'none'; connect-src 'self' <api> <ws>; img-src/media-src 'self' https://<gcs>` — no
  `unsafe-inline` scripts.
- `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`,
  `Strict-Transport-Security`, `Permissions-Policy` minimal (mic only where needed).
- **Tokens:** access in memory; refresh in **HttpOnly + Secure + SameSite=Lax** cookie (ADR-F3) — XSS
  can't read the refresh token; bearer-header auth on state-changing calls limits CSRF.
- **Uploads:** server re-validates MIME/size; user files stored in GCS and served from a separate
  origin / forced `Content-Disposition: attachment` — never executable on the app origin.

### 4b.4 Role rename `tester → learner` (canonical change list)
`role` is plain text (not a PG enum) → **data migration + code**, no `ALTER TYPE`:
1. data migration: `UPDATE users SET role='learner' WHERE role='tester'`; same for
   `allowed_emails.role` + any `admin_emails` seed default.
2. backend: `models/enums.UserRole.learner→learner`; `models/user.py` default + `server_default`;
   `auth_service` provisioning + JWT `role` claim; `config.py` comments; any `require_role`/string
   compares.
3. frontend: `Role` type, `app/guards.tsx`, `store/authStore`, any `=== 'tester'`.
4. contract: `Role = "admin" | "learner"` ([`10`](10-api-contract.md) §9).
Backward-compat: accept a legacy `tester` claim as `learner` for one release if any old JWTs linger
(short token TTL makes this optional).

---

## 5. Quota engine (F10) — the cost defense

### Data model (Postgres)
```mermaid
erDiagram
    USERS ||--|| QUOTAS : has
    USERS ||--o{ USAGE_DAILY : accrues
    QUOTAS {
why text "see backend/02 for DDL"
    }
```
Columns (authoritative DDL in [`backend/02-database-schema.md`](05-database-schema.md)):
- `quotas(user_id, daily_audio_limit_seconds, daily_token_limit, monthly_audio_limit_seconds, enabled)`
- `usage_daily(user_id, day, audio_seconds_used, input_tokens_used, output_tokens_used, est_cost_usd)`

### Enforcement (two-phase: pre-check + post-write)
```mermaid
sequenceDiagram
    participant MW as quota middleware
    participant DB as Postgres
    participant H as handler
    MW->>DB: read quotas + today's usage (single query, row-locked for voice)
    alt metered & over limit
        MW-->>MW: 429 quota_exceeded (remaining=0)
    else ok
        MW->>H: proceed
        H-->>MW: result + measured usage (tokens) 
        MW->>DB: UPSERT usage_daily += tokens, est_cost
    end
```

- **Pre-check** for text routes uses an estimate; **post-write** records actual token
  counts returned by Gemini and recomputes `est_cost_usd` from a price table.
- **Voice metering is continuous** (not just pre-check): the voice service increments
  `audio_seconds_used` as it bridges frames and emits remaining seconds to the client;
  at 0 it gracefully ends the session (ADR-004). Uses an atomic
  `UPDATE … SET audio_seconds_used = audio_seconds_used + :delta` to avoid races across
  instances.
- **Reset:** daily counters keyed by `day` (no cron needed — a new day = a new row);
  monthly via `SUM` over the month or a `usage_monthly` rollup.
- **Defaults (seed):** learner `daily_audio_limit_seconds=600`, `daily_token_limit=200000`;
  admin much higher / `enabled=false` to bypass. Editable per user via `PATCH
  /admin/users/:id/quota`.
- **Global soft ceiling:** a project-wide daily token budget; on breach, degrade to
  Flash-only and alert (defense in depth beyond per-user caps).

### Response surface
- Metered routes return `X-RateLimit-Remaining-Tokens` / `-Audio-Seconds`.
- `429` body carries `details.remaining_*` so the UI can show "limit reached".
- **`GET /me`** returns `quota.enabled`, `remaining_tokens`, `remaining_audio_seconds`, and
  **`quota.breakdown`** (admin-only per-operation day totals from `usage_events`). Learners get
  `breakdown: []`. See [`10`](10-api-contract.md) §4.
- **`PATCH /me/preferences`** shallow-merges cross-device prefs (e.g. `kanji_smart_order`) — see
  [`10`](10-api-contract.md) §4 and [FE 07](../../frontend/docs/07-auth-and-session.md).

### `usage_events.operation` values (metering ledger)
| Operation | When recorded |
|-----------|---------------|
| `material_ingest` | ingestion job completes (per source) |
| `content_generation` | `POST /admin/chapters/{id}/generate` |
| `exercise_improve` | `POST /admin/exercises/{id}/improve` |
| `translator` | each translated turn (streak threshold) |
| `tutor_ask` / voice ops | tutor + speaking routes (when wired) |

Ingestion records `material_ingest` in `ingestion_service` after a successful pipeline run.
- **`GET /me`** returns aggregate quota + `remaining_*`; when `role=admin`, also
  `quota.breakdown: [{ operation, tokens, audio_seconds }]` for today's metered ops
  (`UsageRepo.daily_breakdown`).
- **`PATCH /me/preferences`** — cross-device learner prefs (shallow merge); distinct from onboarding.

### Known `usage_events.operation` values (2026-06)

| operation | When |
|-----------|------|
| `material_ingest` | Ingest job completion (embed + translate + kanji-card tokens) |
| `content_generation` | Admin chapter generate |
| `exercise_improve` | Admin AI improve proposal |
| `kanji_explain` | Kanji study explain |
| `kanji_due_rank` | Personalized due ordering |
| `translator` / `translator_stt` / `translator_tts` | F14 interpreter |
| `stt_stream` | Voice/STT sessions |
| lesson TTS | `record_audio` with meta `source=lesson` |

> **`POST /lessons/exercises/:id/explain`** LLM on cache miss is **not metered yet** (doc 42).

---

## 6. Secrets management

- **Source of truth:** GCP **Secret Manager**. Cloud Run mounts secrets as env vars at
  boot (`--set-secrets`). No secret in the image, repo, or browser.
- **Local dev:** `backend/.env` (gitignored) from `backend/.env.example`. See
  [`06-environment-and-config.md`](26-environment-and-config.md).
- **Rotation:** rotate Gemini/LlamaParse/OAuth keys via new Secret Manager versions;
  Cloud Run picks up on next deploy/restart. Document owners + cadence in [`08`](29-observability-and-cost.md).
- **Least privilege:** the Cloud Run service account has only `secretmanager.versions.access`
  for its named secrets, `storage.objectAdmin` on the materials bucket, and nothing else.

---

## 7. Transport & app hardening

- **HTTPS only**; HSTS at the edge.
- **CORS:** allow only the PWA origin(s) from `FRONTEND_ORIGIN`; credentials enabled for
  the refresh cookie.
- **Security headers:** `Content-Security-Policy` (no inline script in prod), `X-Content-
  Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`,
  `Permissions-Policy: microphone=(self)`.
- **Input validation:** Pydantic models reject unknown fields; upload size/type limits on
  `/library/uploads`.
- **Rate limiting:** per-user quotas double as rate limits; add a coarse IP throttle on
  `/auth/*` to slow brute attempts.
- **Logging hygiene:** never log tokens, audio bytes, or full prompts at INFO; redact
  emails to `u***@domain` in shared logs.

---

## 8. Acceptance criteria (trace)

| AC (from vision) | Test |
|------------------|------|
| Non-allowlisted email denied with "request access" (0-1) | `test_auth_non_allowlisted_denied` |
| Allowlisted learner provisioned with learner quotas (0-1) | `test_auth_provisions_learner_quota` |
| LLM/Live blocked past daily limit; usage recorded (0-2) | `test_quota_blocks_over_limit`, `test_usage_written` |
| Voice stops gracefully at audio cap; remaining shown (1-4) | `test_voice_meter_graceful_stop` |
| Tester cannot read another user's private upload | `test_visibility_filter_enforced` |
| No provider key reaches the browser bundle (X-3) | `test_no_secret_in_bundle` (FE) |

> Next: [`06-environment-and-config.md`](26-environment-and-config.md).

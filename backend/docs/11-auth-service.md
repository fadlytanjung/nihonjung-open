# backend/11 — Auth Service

> Google OAuth → session: code exchange + ID-token verification, allowlist gate, user
> provisioning, JWT minting, and rotating-refresh handling. Implements F9 and the auth half
> of [`12-security-and-quota.md`](12-security-and-quota.md) (ADR-007). Routes are in
> `app/routers/auth.py`; logic in `app/services/auth_service.py`.

---

## 1. Flow (server-side)

```mermaid
sequenceDiagram
    participant PWA
    participant R as auth router
    participant S as AuthService
    participant G as Google
    participant DB as Postgres
    PWA->>R: GET /auth/login?redirect=/speaking
    R->>R: build state+nonce+PKCE (signed, short TTL) → set in cookie
    R-->>PWA: 302 Google consent
    PWA->>G: consent
    G-->>R: GET /auth/callback?code&state
    R->>S: handle_callback(code, state, cookies)
    S->>S: verify state/PKCE/nonce
    S->>G: exchange code → tokens (id_token)
    S->>S: verify id_token (JWKS, aud, iss, exp, nonce)
    S->>DB: allowed_emails contains email?
    alt not allowlisted
        S-->>PWA: 302 /request-access
    else allowlisted
        S->>DB: upsert user + ensure quota (role from admin_emails/allowed_emails)
        S->>S: mint access JWT + refresh (rotating)
        S-->>PWA: set refresh cookie + 302 to redirect with access in fragment/handoff
    end
```

---

## 2. ID-token verification (the security-critical bit)

```python
# app/services/auth_service.py
import time, httpx
from jose import jwt           # python-jose
from app.core.errors import AppError

GOOGLE_ISS = {"https://accounts.google.com", "accounts.google.com"}
JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"

class GoogleVerifier:
    def __init__(self, client_id: str):
        self.client_id = client_id
        self._jwks: dict | None = None
        self._jwks_at = 0.0

    async def _keys(self) -> dict:
        if not self._jwks or time.time() - self._jwks_at > 3600:   # cache JWKS 1h
            async with httpx.AsyncClient(timeout=5) as c:
                self._jwks = (await c.get(JWKS_URL)).json()
            self._jwks_at = time.time()
        return self._jwks

    async def verify(self, id_token: str, expected_nonce: str) -> dict:
        keys = await self._keys()
        try:
            claims = jwt.decode(id_token, keys, algorithms=["RS256"],
                                audience=self.client_id,
                                options={"require": ["exp", "iat", "aud", "iss", "sub"]})
        except Exception as e:
            raise AppError("unauthenticated", 401, "Invalid Google token") from e
        if claims["iss"] not in GOOGLE_ISS:
            raise AppError("unauthenticated", 401, "Bad issuer")
        if claims.get("nonce") != expected_nonce:
            raise AppError("unauthenticated", 401, "Nonce mismatch")
        if not claims.get("email_verified"):
            raise AppError("not_allowlisted", 403, "Email not verified")
        return claims
```

Checks: signature (Google JWKS, cached), `aud` == our client id, `iss`, `exp`/`iat`,
`nonce` we set, `email_verified`. Anything off → reject.

> **Supabase variant (ADR-007):** if using Supabase Auth's Google provider, Supabase performs
> the OAuth dance and issues *its* JWT; our callback validates that token (Supabase JWKS/secret)
> instead of Google directly, then applies the same allowlist/provisioning. `AuthService` hides
> which path is active behind one interface.

---

## 3. Allowlist + provisioning

```python
async def handle_callback(self, code: str, state: str, cookies) -> SessionTokens:
    self._verify_state_pkce(state, cookies)                       # CSRF + PKCE
    tokens = await self._exchange_code(code, code_verifier=cookies["pkce_verifier"])
    claims = await self.verifier.verify(tokens["id_token"], cookies["nonce"])
    email = claims["email"].lower()

    async with self.uow() as (session, repos):
        allow = await repos.allow.get(email)                      # allowed_emails table
        if allow is None:
            raise AppError("not_allowlisted", 403, "Request access")
        role = "admin" if email in self.settings_admin_emails else allow.role
        user = await repos.user.upsert_from_oauth(
            email=email, google_sub=claims["sub"],
            display_name=claims.get("name"), role=role)
        await session.commit()

    return self._issue_session(user)
```

- **Seed:** the `allowed_emails`/`admin_emails` env vars seed the table on first migration
  ([`05-database-schema.md`](05-database-schema.md) §9); the table is canonical thereafter.
- First allowlisted login creates `users` + `quotas` (defaults) atomically.

---

## 4. Token minting & rotation

```python
# app/core/security.py
from datetime import datetime, timedelta, timezone
import uuid, hashlib
from jose import jwt

def mint_access(user, secret: str, ttl_min: int) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode({
        "sub": str(user.id), "role": user.role, "ui_lang": user.ui_lang,
        "iat": now, "exp": now + timedelta(minutes=ttl_min), "jti": str(uuid.uuid4()),
    }, secret, algorithm="HS256")

def decode_access(token: str, secret: str) -> "CurrentUser":
    try:
        c = jwt.decode(token, secret, algorithms=["HS256"])
    except Exception as e:
        raise AppError("unauthenticated", 401, "Invalid or expired token") from e
    return CurrentUser(id=uuid.UUID(c["sub"]), role=c["role"], ui_lang=c["ui_lang"])

def hash_refresh(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()              # store hash, never raw
```

**Refresh rotation** (`POST /auth/refresh`):
```python
async def refresh(self, raw_refresh: str) -> str:
    async with self.uow() as (session, repos):
        rec = await repos.token.by_hash(hash_refresh(raw_refresh))
        if rec is None or rec.revoked_at or rec.expires_at < utcnow():
            # reuse of a revoked token ⇒ theft signal → revoke whole family
            if rec: await repos.token.revoke_family(rec.family_id)
            raise AppError("unauthenticated", 401, "Refresh rejected")
        await repos.token.revoke(rec.id)                          # one-time use
        new_raw = secrets.token_urlsafe(48)
        await repos.token.create(user_id=rec.user_id, family_id=rec.family_id,
                                 token_hash=hash_refresh(new_raw), ttl_days=self.refresh_ttl)
        user = await repos.user.by_id(rec.user_id)
        await session.commit()
    # new refresh set as cookie by the router; access returned in body
    return mint_access(user, ...), new_raw
```

- **Rotating + family revocation:** each refresh invalidates the prior and issues a new one in
  the same `family_id`; presenting a revoked refresh revokes the family (detects theft).
- **Delivery:** refresh as `HttpOnly; Secure; SameSite=Strict` cookie; access in-memory on the
  client ([`12-security-and-quota.md`](12-security-and-quota.md) §3,
  [`frontend/docs/07-auth-and-session.md`](../../frontend/docs/07-auth-and-session.md)).

---

## 5. Middleware integration

`AuthMiddleware` extracts the `Bearer` access token, `decode_access`, and sets
`request.state.user` (or 401 for protected routes). `WS` handlers decode the token from the
`start` frame instead of a header ([`48-realtime-tutor-websocket.md`](48-realtime-tutor-websocket.md),
[`17-translator-websocket.md`](17-translator-websocket.md)). Route guards use
`require_role("admin")` ([`03-project-structure.md`](03-project-structure.md) §4).

---

## 6. Endpoints (contract refs)
`GET /auth/login`, `GET /auth/callback`, `POST /auth/refresh`, `POST /auth/logout`, `GET /me`
— shapes in [`10-api-contract.md`](10-api-contract.md) §4. `/auth/logout` revokes the refresh
family and clears the cookie.

## 7. Acceptance criteria (trace F9 / story 0-1)
| AC | Test |
|----|------|
| Non-allowlisted denied → request-access | `test_callback_not_allowlisted` |
| Allowlisted provisioned as learner + quota | `test_callback_provisions` |
| Tampered/expired id_token rejected | `test_idtoken_verification` |
| Refresh rotates; reused refresh revokes family | `test_refresh_rotation_theft` |

## 8. Decisions (resolved) + open questions

**Resolved (implemented):**
- **Flow = Google *credential* (not redirect).** The PWA's Google button yields an ID-token
  credential → `POST /api/v1/auth/google {credential}`. The backend verifies it server-side
  (`google-auth` `id_token.verify_oauth2_token`, audience = `GOOGLE_OAUTH_CLIENT_ID`) and mints
  **our own** access + refresh tokens, so we own expiry/rotation/revocation. The
  `GET /auth/login`+`/auth/callback` redirect endpoints (and `GOOGLE_OAUTH_CLIENT_SECRET` /
  `OAUTH_REDIRECT_URI`) are **not used**.
- **Refresh delivery = JSON body** (not a cookie). Opaque rotating token (`secrets.token_urlsafe`),
  stored hashed in `refresh_tokens` with family-based theft detection; returned in the login /
  refresh response, replayed via `POST /auth/refresh {refresh_token}`.
- **JWT lib = PyJWT** (HS256) for our tokens (doc sketched python-jose; functionally identical).

**Still open:**
- HS256 → RS256 migration trigger if more services need to verify tokens.
- Whether to harden refresh storage (httpOnly cookie) if the threat model tightens.

> Next: [`42-lessons-delivery-api.md`](42-lessons-delivery-api.md) or [`48-realtime-tutor-websocket.md`](48-realtime-tutor-websocket.md).

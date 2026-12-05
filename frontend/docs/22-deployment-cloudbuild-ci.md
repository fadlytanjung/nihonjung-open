# frontend/22 — Deployment: Cloud Build + Hosting CI

> The PWA build + CI/CD pipeline (`cloudbuild.yaml`), static-hosting deploy (Firebase
> Hosting primary; nginx-container + Cloudflare Pages alternatives in
> [`21-containerization-and-hosting.md`](21-containerization-and-hosting.md)), per-PR preview
> channels, build-time env injection, and cache/header policy. Mirrors the backend pipeline
> ([`backend/docs/28`](../../backend/docs/28-deployment-cloudbuild-cloudrun.md)) but ships static
> assets to a CDN, not Cloud Run.

---

## 1. Why static hosting (not Cloud Run) for the PWA

The PWA is a bundle of static files (HTML/JS/CSS + service worker + manifest). It needs a
global CDN with correct caching + SPA fallback — **not** a server. So the default target is
**Firebase Hosting** (free, global CDN, atomic deploys, preview channels, easy SPA rewrites).
Region-independent by design (ADR-012): the CDN serves close to every user regardless of
where the api runs.

```mermaid
flowchart LR
    push[push / PR] --> trig[Cloud Build trigger]
    trig --> cb[cloudbuild.yaml - frontend]
    cb --> q[install + lint + typecheck + test]
    q --> b["vite build (VITE_* injected)"]
    b --> a[upload dist/ → Firebase Hosting]
    a -->|PR| prev[preview channel URL]
    a -->|main| prod[live channel + CDN]
```

---

## 2. Build-time env injection

Vite inlines `VITE_*` at **build** time (they're public by design — no secrets, ADR-004).
The pipeline injects per-environment values so prod and preview hit the right api:

```bash
# frontend/.env.production (committed values are public; real ones via substitutions)
VITE_API_BASE_URL=https://api.nihonjung.app/api/v1
VITE_WS_BASE_URL=wss://api.nihonjung.app/api/v1
VITE_GOOGLE_CLIENT_ID=__public_oauth_client_id__
VITE_DEFAULT_LOCALE=id
```

In CI these come from Cloud Build **substitutions** (or a non-secret config), so previews can
point at staging api while prod points at prod api.

---

## 3. `cloudbuild.yaml` (frontend)

`frontend/cloudbuild.yaml`:

```yaml
substitutions:
  _API_BASE: https://api.nihonjung.app/api/v1
  _WS_BASE: wss://api.nihonjung.app/api/v1
  _GOOGLE_CLIENT_ID: ""           # public OAuth client id
  _CHANNEL: live                  # 'live' on main; PR triggers override to a preview id

options:
  logging: CLOUD_LOGGING_ONLY

steps:
  # 1) Install (cached via node_modules layer / Cloud Build cache)
  - id: install
    name: node:20-slim
    dir: frontend
    entrypoint: bash
    args: [-ceu, "corepack enable && pnpm install --frozen-lockfile"]

  # 2) Quality gates — fail before building
  - id: verify
    name: node:20-slim
    dir: frontend
    entrypoint: bash
    args:
      - -ceu
      - |
        corepack enable
        pnpm run lint            # eslint (incl. import boundary rules)
        pnpm run typecheck       # tsc --noEmit (strict)
        pnpm run test -- --run   # vitest
        pnpm run test:a11y || true   # token-contrast + axe smoke (non-blocking initially)

  # 3) Build (inject public env)
  - id: build
    name: node:20-slim
    dir: frontend
    entrypoint: bash
    env:
      - VITE_API_BASE_URL=${_API_BASE}
      - VITE_WS_BASE_URL=${_WS_BASE}
      - VITE_GOOGLE_CLIENT_ID=${_GOOGLE_CLIENT_ID}
    args: [-ceu, "corepack enable && pnpm run build"]   # → frontend/dist

  # 4) Deploy to Firebase Hosting (live or a preview channel)
  - id: deploy
    name: gcr.io/firebase/firebase-tools          # or: node + firebase-tools
    dir: frontend
    entrypoint: bash
    args:
      - -ceu
      - |
        if [ "${_CHANNEL}" = "live" ]; then
          firebase deploy --only hosting --project ${PROJECT_ID} --non-interactive
        else
          firebase hosting:channel:deploy ${_CHANNEL} \
            --project ${PROJECT_ID} --expires 7d --non-interactive
        fi
```

PR trigger sets `_CHANNEL=pr-${_PR_NUMBER}` and `_API_BASE` to staging → ephemeral preview
URL posted back to the PR; `main` trigger uses `_CHANNEL=live`.

---

## 4. `firebase.json` (hosting + SPA + cache headers)

`frontend/firebase.json`:

```jsonc
{
  "hosting": {
    "public": "dist",
    "ignore": ["firebase.json", "**/.*", "**/node_modules/**"],
    "rewrites": [{ "source": "**", "destination": "/index.html" }],   // SPA fallback
    "headers": [
      {
        // hashed assets are immutable → cache hard
        "source": "/assets/**",
        "headers": [{ "key": "Cache-Control", "value": "public, max-age=31536000, immutable" }]
      },
      {
        // never cache the entry HTML or the service worker → instant updates
        "source": "/index.html",
        "headers": [{ "key": "Cache-Control", "value": "no-cache" }]
      },
      {
        "source": "/sw.js",
        "headers": [{ "key": "Cache-Control", "value": "no-cache" }]
      },
      {
        "source": "**",
        "headers": [
          { "key": "X-Content-Type-Options", "value": "nosniff" },
          { "key": "Referrer-Policy", "value": "strict-origin-when-cross-origin" },
          { "key": "Permissions-Policy", "value": "microphone=(self)" }
        ]
      }
    ]
  }
}
```

- **Hashed assets** (`dist/assets/*.[hash].js`) are immutable → 1-year cache.
- **`index.html` + `sw.js` are `no-cache`** so a new deploy is picked up immediately and the
  service worker can prompt an update (PWA flow in
  [`09-pwa-and-service-worker.md`](09-pwa-and-service-worker.md)).
- **CSP** is set on the api responses + a `<meta>`/Hosting header; the `microphone=(self)`
  permissions-policy is required for voice + translator mic access.

---

## 5. Cloud Build trigger

```bash
gcloud builds triggers create github \
  --name=deploy-frontend \
  --repo-name=nihonjung --repo-owner=<owner> \
  --branch-pattern='^main$' \
  --included-files='frontend/**' \
  --build-config=frontend/cloudbuild.yaml

# PR preview trigger
gcloud builds triggers create github \
  --name=preview-frontend \
  --repo-name=nihonjung --repo-owner=<owner> \
  --pull-request-pattern='.*' \
  --included-files='frontend/**' \
  --build-config=frontend/cloudbuild.yaml \
  --substitutions=_CHANNEL=pr-$_PR_NUMBER,_API_BASE=https://api-staging.nihonjung.app/api/v1
```

`--included-files='frontend/**'` keeps frontend builds independent from backend
([`backend/docs/28`](../../backend/docs/28-deployment-cloudbuild-cloudrun.md) §4).

---

## 6. CI quality gates

```mermaid
flowchart LR
    A[eslint + import boundaries] --> B[tsc --noEmit strict]
    B --> C[vitest unit + RTL]
    C --> D[vite build + bundle-size check]
    D --> E[a11y/perf smoke - Lighthouse CI]
    E --> F[deploy / preview]
```

- **Bundle-size budget** enforced in build (fail if a route chunk exceeds budget;
  [`24-accessibility-and-performance.md`](24-accessibility-and-performance.md)).
- **Playwright e2e** run on a nightly/`main` trigger against the preview URL (smoke of
  login → speaking → review → translator), per [`23-testing.md`](23-testing.md).

---

## 7. Alternative: container + Cloud Run (parity option)

If we prefer a single deploy substrate, the PWA can ship as an **nginx container** on Cloud
Run instead of Firebase Hosting — Dockerfile, nginx SPA config, and trade-offs are in
[`21-containerization-and-hosting.md`](21-containerization-and-hosting.md). Default remains
Firebase Hosting (simpler, free CDN, native preview channels).

---

## 8. Open questions / to verify

- Final hosting choice: Firebase Hosting vs Cloudflare Pages vs nginx/Cloud Run (latency +
  preview-channel ergonomics from Japan/SEA).
- Whether to gate a11y/perf (`test:a11y`, Lighthouse CI) as blocking once baselined.
- Custom domain + managed TLS + HSTS setup.
- pnpm vs npm in CI (assumed pnpm; align with `package.json` packageManager field).

> Prev: [`21-containerization-and-hosting.md`](21-containerization-and-hosting.md) · Backend
> pipeline: [`backend/docs/28-deployment-cloudbuild-cloudrun.md`](../../backend/docs/28-deployment-cloudbuild-cloudrun.md).

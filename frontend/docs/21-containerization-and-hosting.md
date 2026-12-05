# frontend/21 — Containerization & Hosting

> How the built PWA is served. **Default = Firebase Hosting** (static, global CDN, free,
> preview channels) — the deploy is in [`22-deployment-cloudbuild-ci.md`](22-deployment-cloudbuild-ci.md).
> This doc covers the **alternative nginx-container option** (parity with the backend on Cloud
> Run) + the hosting decision and headers.

---

## 1. Decision: static hosting vs container

```mermaid
flowchart LR
    build[vite build → dist/] --> A[Firebase Hosting - default]
    build --> B[nginx container on Cloud Run - alt]
    A --> cdn[(global CDN)]
    B --> cdn2[(Cloud CDN)]
```

| Option | When | Trade-off |
|--------|------|-----------|
| **Firebase Hosting** (default) | MVP + beyond | zero-ops CDN, atomic deploys, native PR preview channels; separate from Cloud Run |
| **nginx on Cloud Run** | want one substrate/region with the api, or custom edge logic | one deploy story, but you operate the container + lose free preview channels |
| Cloudflare Pages | alt static host | similar to Firebase; pick one |

**Recommendation:** Firebase Hosting for MVP (simplest, best preview DX). Revisit the
container only if we want everything on Cloud Run in `asia-southeast1`.

---

## 2. nginx container (the alternative)

`frontend/Dockerfile`:

```dockerfile
# build stage
FROM node:20-slim AS build
WORKDIR /app
RUN corepack enable
COPY package.json pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY . .
ARG VITE_API_BASE_URL
ARG VITE_WS_BASE_URL
ARG VITE_GOOGLE_CLIENT_ID
RUN pnpm run build                      # → /app/dist

# serve stage
FROM nginx:1.27-alpine AS serve
COPY --from=build /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 8080
CMD ["nginx", "-g", "daemon off;"]
```

`frontend/nginx.conf` (SPA fallback + cache + headers):

```nginx
server {
  listen 8080;
  root /usr/share/nginx/html;

  # hashed assets: immutable, cache hard
  location /assets/ { expires 1y; add_header Cache-Control "public, immutable"; }

  # entry + service worker: never cache → instant updates
  location = /index.html { add_header Cache-Control "no-cache"; }
  location = /sw.js      { add_header Cache-Control "no-cache"; }

  # SPA: everything else → index.html
  location / {
    try_files $uri $uri/ /index.html;
    add_header X-Content-Type-Options "nosniff";
    add_header Referrer-Policy "strict-origin-when-cross-origin";
    add_header Permissions-Policy "microphone=(self)";   # mic for voice/translator
  }
}
```

Build-time `VITE_*` are passed as `--build-arg` (public values only). Deploy as a Cloud Run
service if chosen.

---

## 3. Caching & headers (both options)

Identical policy whichever host (mirrors [`22`](22-deployment-cloudbuild-ci.md) §4):
- hashed `/assets/**` → `max-age=31536000, immutable`
- `index.html` + `sw.js` → `no-cache` (PWA update flow, [`09`](09-pwa-and-service-worker.md))
- security headers: `nosniff`, `Referrer-Policy`, `Permissions-Policy: microphone=(self)`,
  plus a CSP (no inline script in prod).

---

## 4. Custom domain & TLS
Managed TLS via the host (Firebase/Cloudflare) or a Cloud Run domain mapping; add HSTS at the
edge. The api lives on a separate origin (`api.…`) → CORS allows the PWA origin
([`backend/docs/12-security-and-quota.md`](../../backend/docs/12-security-and-quota.md)).

## 5. Open questions / to verify
- Final host choice (Firebase vs Cloudflare vs nginx/Cloud Run) — latency from SEA/JP +
  preview-channel ergonomics.
- CSP allowlist (Google OAuth, our api, our WS, any CDN).

> Deploy/CI: [`22-deployment-cloudbuild-ci.md`](22-deployment-cloudbuild-ci.md). Next:
> [`23-testing.md`](23-testing.md).

# frontend/20 — Environment & Build

> Vite configuration, **public** `VITE_*` env (no secrets, ADR-004), build optimization, and
> the bundle budget. Deploy/CI is [`22-deployment-cloudbuild-ci.md`](22-deployment-cloudbuild-ci.md);
> this doc is the build itself.

---

## 1. Environment (`VITE_*` — all public by design)

The PWA holds no secrets; everything it needs is public and inlined at build time.

```bash
# frontend/.env.example
VITE_API_BASE_URL=http://localhost:8080/api/v1
VITE_WS_BASE_URL=ws://localhost:8080/api/v1
VITE_GOOGLE_CLIENT_ID=__public_oauth_client_id__   # public by design
VITE_DEFAULT_LOCALE=id
```

Per-environment values are injected by CI substitutions (prod → prod api, preview → staging
api; [`22`](22-deployment-cloudbuild-ci.md) §2). A typed accessor avoids `import.meta.env`
sprinkled everywhere:

```ts
// shared/config.ts
export const config = {
  apiBase: import.meta.env.VITE_API_BASE_URL,
  wsBase: import.meta.env.VITE_WS_BASE_URL,
  googleClientId: import.meta.env.VITE_GOOGLE_CLIENT_ID,
  defaultLocale: (import.meta.env.VITE_DEFAULT_LOCALE ?? "id") as "id" | "en",
} as const;
```

---

## 2. `vite.config.ts`

```ts
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { VitePWA } from "vite-plugin-pwa";
import path from "node:path";

export default defineConfig({
  plugins: [react(), VitePWA({ /* manifest + Workbox — see frontend/09 */ })],
  resolve: { alias: { "@": path.resolve(__dirname, "src") } },   // @/* → src/*
  build: {
    target: "es2022",
    sourcemap: true,
    rollupOptions: {
      output: {
        manualChunks: {
          react: ["react", "react-dom", "react-router"],
          query: ["@tanstack/react-query"],
          motion: ["motion"],                 // animation core
          furigana: ["kuroshiro", "kuroshiro-analyzer-kuromoji"],  // heavy → its own lazy chunk
        },
      },
    },
  },
});
```

- **Path alias `@/`** → `src/` (matches every code sample in these docs).
- **Manual chunks** split the heavy, rarely-changing deps so app code invalidates
  independently; **furigana analyzer** is isolated and lazy-loaded (not in the entry).

---

## 3. Code-splitting & lazy boundaries

- **Route-level** chunks (`lazy()` per page, [`08-routing-and-navigation.md`](08-routing-and-navigation.md)).
- **On-demand** heavy libs: `lottie-react` + `canvas-confetti` (celebrations,
  [`25`](25-motion-and-gamification.md)), `kuroshiro` (romaji/furigana render) — all dynamic
  `import()` only when first needed.
- **Prefetch** the 5 primary tab routes on idle for instant navigation.

---

## 4. Bundle budget (enforced in CI)

| Asset | Budget (gzipped) |
|-------|------------------|
| Entry (app shell + first route) | ≤ 160 KB |
| Any route chunk | ≤ 90 KB |
| `motion` chunk | ≤ 50 KB |
| furigana chunk (lazy) | off critical path |
| Total initial JS | ≤ 230 KB |

A CI step (`vite build` + size check) fails the build if a budget is exceeded
([`24-accessibility-and-performance.md`](24-accessibility-and-performance.md),
[`22`](22-deployment-cloudbuild-ci.md) §6).

---

## 5. Scripts

```jsonc
// package.json
{ "scripts": {
  "dev": "vite", "build": "tsc -b && vite build", "preview": "vite preview",
  "lint": "eslint .", "typecheck": "tsc --noEmit",
  "test": "vitest", "test:e2e": "playwright test",
  "gen:api": "openapi-typescript $VITE_API_BASE_URL/openapi.json -o src/shared/api/wire.ts"
}}
```

## 6. Open questions / to verify
- Exact `manualChunks` split vs Vite defaults after measuring real bundle.
- pnpm vs npm (align `packageManager` field with CI, [`22`](22-deployment-cloudbuild-ci.md)).

> Next: [`21-containerization-and-hosting.md`](21-containerization-and-hosting.md).

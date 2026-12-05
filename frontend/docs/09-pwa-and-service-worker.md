# frontend/09 — PWA & Service Worker

> Installability, the Workbox service worker, caching strategy, and the update flow. Goal:
> the app installs like a native app, launches instantly, and **works offline** for SRS +
> downloaded readings (stories X-1, X-2). Hosting/headers in
> [`22-deployment-cloudbuild-ci.md`](22-deployment-cloudbuild-ci.md).

---

## 1. `vite-plugin-pwa` config

```ts
// vite.config.ts (excerpt)
import { VitePWA } from "vite-plugin-pwa";

export default defineConfig({
  plugins: [
    react(),
    VitePWA({
      registerType: "prompt",                 // ask before activating a new SW (no surprise reloads mid-session)
      injectRegister: null,                    // we register manually in main.tsx
      workbox: {
        globPatterns: ["**/*.{js,css,html,woff2}"],   // precache the app shell
        navigateFallback: "/index.html",               // SPA offline navigation
        navigateFallbackDenylist: [/^\/api\//],        // never serve API from the SW shell
        runtimeCaching: [
          {
            // GET reference/content data: stale-while-revalidate (fast + fresh-ish)
            urlPattern: ({ url }) => url.pathname.startsWith("/api/v1/reader") ||
                                     url.pathname.startsWith("/api/v1/kanji"),
            handler: "StaleWhileRevalidate",
            options: { cacheName: "content", expiration: { maxEntries: 500, maxAgeSeconds: 604800 } },
          },
          {
            // fonts: cache-first, long-lived
            urlPattern: ({ request }) => request.destination === "font",
            handler: "CacheFirst",
            options: { cacheName: "fonts", expiration: { maxEntries: 20, maxAgeSeconds: 31536000 } },
          },
        ],
      },
      manifest: {
        name: "NihonJung", short_name: "NihonJung",
        description: "Practice Japanese for travel, work & everyday life in Japan.",
        theme_color: "#b5482f", background_color: "#0f1117",
        display: "standalone", orientation: "portrait", start_url: "/",
        icons: [
          { src: "/icons/192.png", sizes: "192x192", type: "image/png" },
          { src: "/icons/512.png", sizes: "512x512", type: "image/png" },
          { src: "/icons/maskable.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
        ],
      },
    }),
  ],
});
```

**Caching policy:**
- **App shell** (JS/CSS/HTML/fonts) → precached → instant launch + offline boot.
- **Mutations + auth + voice/translator WS** → **never** cached (denylist `/api/`); they
  require network and are handled by React Query's offline-first queueing, not the SW.
- **Reader/kanji GETs** → stale-while-revalidate so downloaded readings open offline.

---

## 2. Update flow (no surprise reloads)

```mermaid
flowchart LR
    A[new deploy - sw.js changes] --> B[SW installs in background]
    B --> C[waiting state - prompt user]
    C -->|Update now| D[skipWaiting + reload]
    C -->|Later| E[activate on next cold start]
```

```tsx
// main.tsx
import { registerSW } from "virtual:pwa-register";
const updateSW = registerSW({
  onNeedRefresh() { showUpdateToast(() => updateSW(true)); },   // "New version — Update"
  onOfflineReady() { showToast("Ready to work offline"); },
});
```

`registerType: "prompt"` means a new SW waits and we surface a toast — we never hot-reload
during a live voice/translator session. `index.html` + `sw.js` are served `no-cache`
([`22`](22-deployment-cloudbuild-ci.md) §4) so updates are detected immediately.

---

## 3. Install prompt

```tsx
// app/layout/InstallPrompt.tsx
export function useInstallPrompt() {
  const [deferred, setDeferred] = useState<BeforeInstallPromptEvent | null>(null);
  useEffect(() => {
    const h = (e: Event) => { e.preventDefault(); setDeferred(e as BeforeInstallPromptEvent); };
    window.addEventListener("beforeinstallprompt", h);
    return () => window.removeEventListener("beforeinstallprompt", h);
  }, []);
  return {
    canInstall: !!deferred,
    promptInstall: async () => { await deferred?.prompt(); setDeferred(null); },
  };
}
```

Shown contextually (e.g. after a first successful review), not as an intrusive banner. iOS
(no `beforeinstallprompt`) gets a one-time "Add to Home Screen" hint.

---

## 4. Offline detection & indicator

```ts
// shared/hooks/useOnline.ts
export function useOnline() {
  const [online, setOnline] = useState(navigator.onLine);
  useEffect(() => {
    const on = () => setOnline(true), off = () => setOnline(false);
    window.addEventListener("online", on); window.addEventListener("offline", off);
    return () => { window.removeEventListener("online", on); window.removeEventListener("offline", off); };
  }, []);
  return online;
}
```

A persistent `OfflineBanner` appears when offline; features that need network (voice,
translator, RAG tutor) show an `EmptyState` instead of failing, while SRS + cached reader keep
working ([`10-offline-sync-indexeddb.md`](10-offline-sync-indexeddb.md)).

---

## 5. What works offline (story X-2)

| Capability | Offline? |
|------------|:-------:|
| SRS review (due cards cached) | ✅ optimistic + queued |
| Downloaded reader passages | ✅ |
| Dashboard (last cached) | ✅ read-only |
| Speaking / Translator / RAG tutor | ❌ needs network (clear empty state) |
| Login / ingest / admin | ❌ |

## 6. Acceptance criteria (trace X-1, X-2)
| AC | Test |
|----|------|
| Installs, full-screen, mic prompts correctly | e2e `pwa.install.spec` |
| Cold offline launch → due reviews work | e2e `offline.review.spec` |
| New deploy prompts update, no mid-session reload | `sw.update.test` |

## 7. Open questions / to verify
- Background Sync API vs. in-app flush on reconnect for the review queue (see doc 10).
- iOS PWA limitations (storage eviction, no install event) — document fallbacks.
- Precache size budget vs. furigana analyzer (lazy-loaded, not precached).

> Next: [`10-offline-sync-indexeddb.md`](10-offline-sync-indexeddb.md).

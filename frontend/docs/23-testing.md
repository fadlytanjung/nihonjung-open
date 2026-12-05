# frontend/23 — Testing

> The frontend test strategy: **Vitest + Testing Library** (units/components), **MSW** for
> REST **and WebSocket** mocking (voice/translator), **Playwright** e2e for the critical
> journeys, plus the i18n key-parity, a11y, and bundle-size guards. Mirrors
> [`backend/docs/30-testing.md`](../../backend/docs/30-testing.md); every AC maps to a test.

---

## 1. Pyramid

```mermaid
flowchart TB
    e[e2e: Playwright - login→review→speak→translate] --> c[component: RTL + MSW]
    c --> u[unit: hooks, caseMap, fsrs client, rank, sync engine]
    u:::big
    classDef big fill:#dff
```

| Level | Tool | What |
|-------|------|------|
| unit | Vitest | hooks, `caseMapper`, `ts-fsrs` wrapper, rank math, sync engine, query keys |
| component | Vitest + RTL + MSW | screens render + interact against mocked api |
| e2e | Playwright | real browser journeys on a preview build (mic + WS mocked) |

---

## 2. MSW — REST + WebSocket mocks

```ts
// tests/msw/handlers.ts
import { http, HttpResponse, ws } from "msw";

export const handlers = [
  http.get("*/api/v1/me", () => HttpResponse.json(fakeMe())),
  http.get("*/api/v1/srs/due", () => HttpResponse.json({ items: fakeDue(5) })),
  http.post("*/api/v1/srs/sync", async ({ request }) => HttpResponse.json(applySync(await request.json()))),
  http.post("*/api/v1/tutor/ask", () => HttpResponse.json(fakeGroundedAnswer())),

  // WebSocket: drive the voice/translator protocol deterministically
  ws.link("*/api/v1/translator/session").addEventListener("connection", ({ client }) => {
    client.addEventListener("message", (e) => {
      const m = JSON.parse(e.data as string);
      if (m.type === "start") {
        client.send(JSON.stringify({ type: "interpretation", source_lang: "ja",
          source_text: "いらっしゃいませ", target_lang: "id", translated_text: "Selamat datang", is_final: true }));
        client.send(JSON.stringify({ type: "quota", remaining_audio_seconds: 480 }));
      }
    });
  }),
];
```

MSW's WS support lets us test the **full caption/quota/direction-swap flow** with no backend
([`06-websocket-client.md`](06-websocket-client.md), [`13-feature-translator.md`](13-feature-translator.md)).

---

## 3. Component test example

```tsx
// features/kanji/__tests__/RatingBar.test.tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

test("rating advances and reports", async () => {
  const onRate = vi.fn();
  render(<RatingBar intervals={{1:"<1m",2:"8m",3:"4d",4:"9d"}} onRate={onRate} />);
  await userEvent.click(screen.getByRole("button", { name: /good/i }));
  expect(onRate).toHaveBeenCalledWith(3);
});
```

Tests run with `MotionConfig reducedMotion="always"` so animations resolve instantly and
don't flake; a separate suite asserts reduced-motion parity (no confetti, flip→fade).

---

## 4. e2e journeys (Playwright)

```ts
// e2e/review.spec.ts
test("daily review clears the deck", async ({ page }) => {
  await loginAsTester(page);                       // seeded session
  await page.goto("/kanji");
  for (let i = 0; i < 5; i++) {
    await page.getByRole("button", { name: /show answer/i }).click();
    await page.getByRole("button", { name: /good/i }).click();
  }
  await expect(page.getByText(/all caught up|nice work/i)).toBeVisible();
});
```

Critical specs: `auth.denied` (non-allowlisted), `offline.review` (X-2), `speaking.happy`,
`translator.swap`, `i18n.switch`, `pwa.install`. Run against a Firebase **preview** build in CI
([`22`](22-deployment-cloudbuild-ci.md)).

---

## 5. Guards (must pass in CI)

| Guard | Test |
|-------|------|
| i18n key parity (id == en keys) | `i18n.keyparity.test` ([`11`](11-i18n.md)) |
| No token in localStorage/sessionStorage | `no-token-storage.test` ([`07`](07-auth-and-session.md)) |
| No secret in the built bundle | `bundle.no-secret.test` (greps `dist/`) |
| **No "N4/N5/JLPT" in user-facing strings** | `copy.no-jlpt.test` (scans locale bundles, [`11`](11-i18n.md)) |
| Reduced-motion parity | `a11y.reducedmotion.test` |
| Bundle size budget | `vite build` + size check ([`20`](20-environment-and-build.md)) |
| a11y smoke (axe) | `axe.smoke.test` ([`24`](24-accessibility-and-performance.md)) |

> The **copy.no-jlpt** guard enforces the positioning rule
> ([`/docs/00-overview.md`](../../docs/00-overview.md), [`11-i18n.md`](11-i18n.md)): JLPT level
> must never appear in UI copy.

## 6. Tooling
`vitest` (jsdom), `@testing-library/react` + `user-event`, `msw`, `@playwright/test`. Coverage
target ≥ 80% on hooks + shared logic; UI covered by component/e2e.

## 7. Open questions / to verify
- Playwright against preview URL vs local `vite preview` in CI.
- Visual regression (optional) for the design system primitives.

> Backend mirror: [`backend/docs/30-testing.md`](../../backend/docs/30-testing.md). Next:
> [`24-accessibility-and-performance.md`](24-accessibility-and-performance.md).

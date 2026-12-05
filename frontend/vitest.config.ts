import { fileURLToPath, URL } from "node:url";

import { defineConfig } from "vitest/config";

// Unit tests (frontend/docs/23). `*.test.ts` is pure logic and runs in plain Node — anything
// that needs a browser API takes it as an injected dependency. `*.test.tsx` renders components
// and opts into jsdom with a `// @vitest-environment jsdom` first line.
export default defineConfig({
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  test: { environment: "node", include: ["src/**/*.test.{ts,tsx}"] },
});

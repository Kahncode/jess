// @vitest-environment node
// The gallery is for reviews in development: a production build leaves it out (router.ts).
import { fileURLToPath } from "node:url";

import { build, type Rolldown } from "vite";
import { expect, it, vi } from "vitest";

const root = fileURLToPath(new URL("..", import.meta.url));

it("leaves the gallery out of the production build", async () => {
  // Vitest sets NODE_ENV to test, which would build for development: `pnpm build` runs with none
  vi.stubEnv("NODE_ENV", "production");
  const outputs = (await build({
    root,
    logLevel: "silent",
    // In memory, without the service worker's files: the build's output in dist/ stays as it was
    build: { write: false, outDir: "node_modules/.tmp/build-test" },
  })) as Rolldown.RolldownOutput | Rolldown.RolldownOutput[];
  vi.unstubAllEnvs();
  const files = [outputs].flat().flatMap((output) => output.output);
  const code = files.map((file) => (file.type === "chunk" ? file.code : String(file.source)));
  expect(code.some((text) => text.includes("One icon per action"))).toBe(false);
  expect(code.some((text) => text.includes("/gallery"))).toBe(false);
  // The search finds what it looks for: the app's own words are there
  expect(code.some((text) => text.includes("Nothing here"))).toBe(true);
}, 60_000);

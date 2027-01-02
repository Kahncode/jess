// The end-to-end journeys (docs/guides/end-to-end.md): the real stack against a fake Google, on a computer and on a phone.
// `uv run scripts/e2e.py` starts the stack and runs them; never `playwright test` alone.

import { defineConfig, devices } from "@playwright/test";

import { ADDRESS } from "./stack";

// The journeys' own dates are where the browser is, whatever the machine's time zone
const ZONE = "Europe/Brussels";
process.env.TZ = ZONE;

export default defineConfig({
  outputDir: "../test-results",
  // One Jess, one user: the journeys take turns, each on a Jess emptied for it
  workers: 1,
  // A journey that passes on a second try is flaky: its cause is fixed, never retried
  retries: 0,
  forbidOnly: Boolean(process.env.CI),
  timeout: 60_000,
  expect: { timeout: 10_000 },
  reporter: [["list"], ["html", { outputFolder: "../playwright-report", open: "never" }]],
  use: {
    baseURL: ADDRESS,
    locale: "en-GB",
    timezoneId: ZONE,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    // A microphone that beeps: what the models hear in it, a journey says (models.hears)
    permissions: ["microphone"],
    launchOptions: {
      args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"],
    },
  },
  projects: [
    { name: "desktop", use: devices["Desktop Chrome"] },
    { name: "phone", use: devices["Pixel 7"] },
  ],
});

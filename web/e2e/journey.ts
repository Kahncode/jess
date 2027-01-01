// What every journey starts from: a Jess just installed, a fake Google and a fake OpenRouter just started, a browser with a passkey device.
// `page` is that browser before anything is set up; `jess` is one signed in, with the onboarding behind it.

import { test as base, expect, type Locator, type Page } from "@playwright/test";

import { Google } from "./google";
import { Models } from "./models";
import { ADDRESS, emptyJess, setupCode } from "./stack";

/** Every step of this release's onboarding, and each feature its Inbox suggests (web/src/routes/setup/steps.ts). */
export const STEPS = [
  "sign-in",
  "you",
  "recovery-kit",
  "models",
  "help",
  "calendar",
  "windows",
  "brain-dump",
  "first-plan",
  "routines",
  "trust",
  "home-route",
  "backups",
  "feature:import",
  "feature:mail",
];

/** A device that makes and gives passkeys without asking, in the place of a fingerprint. */
async function addPasskeyDevice(page: Page): Promise<void> {
  const session = await page.context().newCDPSession(page);
  await session.send("WebAuthn.enable");
  await session.send("WebAuthn.addVirtualAuthenticator", {
    options: {
      protocol: "ctap2",
      transport: "internal",
      hasResidentKey: true,
      hasUserVerification: true,
      isUserVerified: true,
      automaticPresenceSimulation: true,
    },
  });
}

/** The onboarding's first step: the code from the server makes this device's passkey, and Jess's user. */
export async function createPasskey(page: Page): Promise<void> {
  await page.goto("/");
  await page.getByLabel("Setup code").fill(setupCode());
  await page.getByRole("button", { name: "Create a passkey" }).click();
  await expect(page.getByRole("heading", { name: "What should I call you?" })).toBeVisible();
}

/**
 * Answer a card with this button of it, pressed again while the card stays. One that asks for a yes ignores presses for
 * a moment when it takes the place of an answered one (ARMING_MS, web/src/routes/inbox/answering.ts), and the page shows it
 * only by staying as it is. Find the button inside its card: the next card may have one with the same name.
 */
export async function answerCard(button: Locator): Promise<void> {
  await button.click();
  await expect(async () => {
    try {
      // Longer than an answered card takes to step out
      await expect(button).toBeHidden({ timeout: 1000 });
    } catch (stays) {
      await button.click({ timeout: 1000 });
      throw stays;
    }
  }).toPass({ timeout: 10_000 });
}

/** A write of the signed-in page to Jess's API, for what a journey needs there but isn't about. */
export async function write<T = unknown>(
  page: Page,
  method: "POST" | "PUT" | "PATCH",
  path: string,
  body: object = {},
): Promise<T> {
  const answer = await page.evaluate(
    async ([method, path, body]) => {
      const headers = {
        "Content-Type": "application/json",
        "X-Jess-CSRF": "1",
        "Idempotency-Key": crypto.randomUUID(),
      };
      const sent = await fetch(path, { method, headers, body });
      return { ok: sent.ok, status: sent.status, text: await sent.text() };
    },
    [method, path, JSON.stringify(body)] as const,
  );
  if (!answer.ok) throw new Error(`${method} ${path}: ${String(answer.status)} ${answer.text}`);
  return JSON.parse(answer.text) as T;
}

/** The same with the app closed, as from outside: the browser's session, and no page of Jess open. */
export async function writeClosed(
  page: Page,
  method: "POST" | "PUT",
  path: string,
  data: object,
): Promise<void> {
  const headers = {
    Origin: ADDRESS,
    "X-Jess-CSRF": "1",
    "Idempotency-Key": crypto.randomUUID(),
  };
  const answer = await page.context().request.fetch(ADDRESS + path, { method, headers, data });
  if (!answer.ok())
    throw new Error(`${method} ${path}: ${String(answer.status())} ${await answer.text()}`);
}

/** What Jess's API answers the signed-in page. */
export async function read<T>(page: Page, path: string): Promise<T> {
  return (await page.evaluate(async (at) => (await fetch(at)).json() as unknown, path)) as T;
}

export async function openWeek(jess: Page): Promise<void> {
  await jess.getByRole("link", { name: "Week" }).click();
}

interface Journey {
  google: Google;
  /** The fake OpenRouter: what the models say next. */
  models: Models;
  /** Signed in, with the spaces Work and Personal, on Today. */
  jess: Page;
  /** The onboarding's steps you met: a step left out is one a newer release added since. */
  met: string[];
}

export const test = base.extend<Journey>({
  met: [STEPS, { option: true }],

  // Every journey takes it, asked for or not: it starts from nothing
  google: [
    async ({ playwright }, provide) => {
      emptyJess();
      const request = await playwright.request.newContext();
      const google = new Google(request);
      await google.reset();
      await provide(google);
      await request.dispose();
    },
    { auto: true },
  ],

  models: [
    async ({ playwright }, provide) => {
      const request = await playwright.request.newContext();
      const models = new Models(request);
      await models.reset();
      await provide(models);
      await request.dispose();
    },
    { auto: true },
  ],

  page: async ({ page }, provide) => {
    await addPasskeyDevice(page);
    await provide(page);
  },

  jess: async ({ page, met }, provide) => {
    await createPasskey(page);
    await write(page, "PUT", "/api/onboarding/help", { spaces: ["Work", "Personal"], labels: [] });
    await write(page, "POST", "/api/onboarding/finish", { keys: met });
    await page.goto("/");
    await expect(page).toHaveURL("/today");
    await provide(page);
  },
});

export { expect };

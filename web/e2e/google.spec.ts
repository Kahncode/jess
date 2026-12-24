// Two Google accounts (features §18b, §18c): a personal one connected in the onboarding, then a work one with contacts
// switched off in its app, fixed and tested again. Google is the fake one; both accounts sign in through its app.

import type { Page } from "@playwright/test";

import { ACCOUNT, APP } from "./google";
import { createPasskey, expect, test, write } from "./journey";
import { GOOGLE } from "./stack";

const WORK = "2002";

/** From the guide to Google and back, as this account. */
async function signIn(page: Page, account: string): Promise<void> {
  await page.getByLabel("Client ID").fill(APP.client_id);
  await page.getByLabel("Client secret").fill(APP.client_secret);
  await page.getByRole("button", { name: "Sign in at Google" }).click();
  await page.waitForURL((url) => url.href.startsWith(GOOGLE));
  await page.locator(`button[value="${account}"]`).click();
}

test("you connect two Google accounts, and fix what one is missing", async ({ page, google }) => {
  const main = { id: "robin@example.org", summary: "Robin", accessRole: "owner", primary: true };
  await google.addAccount(WORK, [main]);
  await createPasskey(page);
  await write(page, "PUT", "/api/onboarding/help", { spaces: ["Work", "Personal"], labels: [] });

  await page.goto("/setup/calendar");
  await page.getByRole("button", { name: "Connect Google" }).click();
  await signIn(page, ACCOUNT);
  await expect(page.getByRole("heading", { name: "Your calendars are in" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "It works" })).toBeVisible();
  await expect(page.getByText("I created it, added an event and removed it")).toBeVisible();
  await expect(page.getByText("Family")).toBeVisible();

  await google.switch({ switched_off: ["people"] });
  await page.getByRole("button", { name: "Add another account" }).click();
  await page.getByRole("button", { name: /^A work or school account/ }).click();
  await signIn(page, WORK);
  await expect(page.getByRole("heading", { name: "One thing is missing" })).toBeVisible();
  await expect(page.getByText("Contacts are off in your Google app")).toBeVisible();
  // One Jess calendar is enough
  await expect(page.getByText("The Jess calendar is in your other account")).toBeVisible();

  await google.switch({ switched_off: [] });
  await page.getByRole("button", { name: "Test again" }).click();
  await expect(page.getByRole("heading", { name: "It works" })).toBeVisible();

  await page.goto("/settings/connections");
  for (const [space, account] of [
    ["Work", "Google, work account"],
    ["Personal", "Google, personal account"],
  ] as const) {
    const row = page.getByRole("region", { name: space, exact: true }).getByRole("button");
    await expect(row).toContainText(account);
    await expect(row).toContainText("Working");
  }
});

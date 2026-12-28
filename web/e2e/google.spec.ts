// Two Google accounts (features §18b, §18c): a personal one connected in the onboarding, then a work one with contacts
// switched off in its app and no mail, fixed and tested again. Then sending is allowed on the first, and taken back
// (D141). Google is the fake one; both accounts sign in through its app.

import type { Page } from "@playwright/test";

import { ACCOUNT, APP } from "./google";
import { connect } from "./connect";
import { answerCard, createPasskey, expect, STEPS, test, write } from "./journey";
import { GOOGLE } from "./stack";

const WORK = "2002";

/** What Google asks to allow, on its sign-in page. */
const asked = (page: Page, scope: string) =>
  page.locator(`input[name="allowed"][value$="/${scope}"]`);

/** From the guide to Google and back, as this account, with or without its mail. */
async function signIn(page: Page, account: string, mail: boolean): Promise<void> {
  await page.getByLabel("Client ID").fill(APP.client_id);
  await page.getByLabel("Client secret").fill(APP.client_secret);
  await page.getByRole("button", { name: "Sign in at Google" }).click();
  await page.waitForURL((url) => url.href.startsWith(GOOGLE));
  await expect(asked(page, "calendar.events.readonly")).toHaveCount(1);
  await expect(page.locator('input[value*="gmail"]')).toHaveCount(mail ? 3 : 0);
  await page.locator(`button[value="${account}"]`).click();
}

test("you connect two Google accounts, and fix what one is missing", async ({ page, google }) => {
  const main = { id: "robin@example.org", summary: "Robin", accessRole: "owner", primary: true };
  await google.addAccount(WORK, [main]);
  await createPasskey(page);
  await write(page, "PUT", "/api/onboarding/help", { spaces: ["Work", "Personal"], labels: [] });

  await page.goto("/setup/calendar");
  await page.getByRole("button", { name: "Connect Google" }).click();
  await signIn(page, ACCOUNT, true);
  await expect(page.getByRole("heading", { name: "Your calendars and mail are in" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "It works" })).toBeVisible();
  await expect(page.getByText("I created it, added an event and removed it")).toBeVisible();
  await expect(page.getByText("I wrote a draft and removed it")).toBeVisible();
  await expect(page.getByText("You left it off. I tried, and Google refused")).toBeVisible();
  await expect(page.getByText("Family")).toBeVisible();

  await google.switch({ switched_off: ["people"] });
  await page.getByRole("button", { name: "Add another account" }).click();
  await page.getByRole("button", { name: /^A work or school account/ }).click();
  await page.getByRole("switch", { name: "Use mail in this account" }).click();
  await signIn(page, WORK, false);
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

test("you allow sending on an account, and take it back", async ({ jess }) => {
  const connection = await connect(jess);
  await write(jess, "PUT", `${connection}/mail`, { on: true });
  await jess.goto(`/settings/connections?open=${connection.split("/").at(-1) ?? ""}`);
  await jess.getByRole("button", { name: "Reconnect" }).click();
  await jess.locator(`button[value="${ACCOUNT}"]`).click();
  await expect(jess.getByText("I wrote a draft and removed it")).toBeVisible();
  await jess.getByRole("button", { name: "Done" }).click();

  // For that permission alone, and left unticked there
  await jess.getByRole("switch", { name: "Send" }).click();
  await expect(asked(jess, "gmail.send")).toHaveCount(1);
  await expect(asked(jess, "gmail.readonly")).toHaveCount(0);
  await asked(jess, "gmail.send").uncheck();
  await jess.locator(`button[value="${ACCOUNT}"]`).click();
  await expect(jess.getByRole("heading", { name: "One thing is missing" })).toBeVisible();
  await expect(jess.getByText("I can't send mail")).toBeVisible();

  await jess.getByRole("button", { name: "Sign in again" }).click();
  await jess.locator(`button[value="${ACCOUNT}"]`).click();
  await expect(jess.getByText("I can send mail")).toBeVisible();
  await jess.getByRole("button", { name: "Done" }).click();

  await jess.getByRole("switch", { name: "Send" }).click();
  await expect(jess.getByText(/^Off, so I never send, though Google would let me/)).toBeVisible();
  await jess.getByRole("button", { name: "Sign in again" }).click();
  await expect(asked(jess, "gmail.send")).toHaveCount(0);
  await jess.locator(`button[value="${ACCOUNT}"]`).click();
  await expect(jess.getByRole("heading", { name: "It works again" })).toBeVisible();
  await jess.getByRole("button", { name: "Done" }).click();
  await jess.goto(`/settings/connections?open=${connection.split("/").at(-1) ?? ""}`);
  await expect(jess.getByText("Asks before every send")).toBeVisible();
});

test.describe("connected before mail was there", () => {
  test.use({ met: STEPS.filter((step) => step !== "feature:mail") });

  test("an account suggests it once", async ({ jess }, { project }) => {
    await connect(jess);
    const open = async () => {
      const read = jess.waitForResponse((answer) => answer.url().endsWith("/api/decisions"));
      await jess.goto("/inbox");
      await read;
      if (project.name === "phone") await jess.getByRole("button", { name: "All" }).click();
    };
    const card = jess.getByRole("button", { name: /^Connect your mail too\?/ });
    // Raised as the app opened, so there at the next look
    await expect(async () => {
      await open();
      await expect(card).toHaveCount(1, { timeout: 2000 });
    }).toPass({ timeout: 20_000 });
    await card.click();
    const question = jess.getByRole("region", { name: "Connect your mail too?" });
    await answerCard(question.getByRole("button", { name: "Skip for now" }));
    await expect(jess.getByText("Skipped. It's in Settings when you want it.")).toBeVisible();

    await jess.goto("/today");
    await expect(jess.getByRole("link", { name: "Projects" })).toBeVisible();
    await open();
    await expect(card).toHaveCount(0);
  });
});

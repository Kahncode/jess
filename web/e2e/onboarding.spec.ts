// The onboarding (features §4b), from a Jess just installed to Today, then back in with the passkey it made.

import { createPasskey, expect, test } from "./journey";

test("you set Jess up, then sign in again with your passkey", async ({ page }) => {
  await createPasskey(page);

  await page.getByLabel("Name", { exact: true }).fill("Robin");
  await page.getByRole("button", { name: "Continue" }).click();

  await expect(page.getByRole("heading", { name: "Save your recovery kit" })).toBeVisible();
  await page.getByRole("button", { name: "Later" }).click();

  await expect(page.getByRole("heading", { name: "Give me a model to think with" })).toBeVisible();
  await page.getByRole("button", { name: "Skip for now" }).click();

  await page.getByRole("button", { name: "Family" }).click();
  await page.getByRole("button", { name: "Continue" }).click();

  await expect(
    page.getByRole("heading", { name: "Connect your calendars and mail" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Skip for now" }).click();

  await expect(page.getByRole("heading", { name: "When do you do what?" })).toBeVisible();
  const work = page.getByRole("button", { name: /^Work, Monday/ });
  await work.press("Shift+ArrowUp");
  await expect(work).toHaveAccessibleName(/17:30|5:30/);
  await expect(page.getByRole("button", { name: /Undo/ })).toBeVisible();
  await page.getByRole("button", { name: "Use this week" }).click();

  // Without a model there is nothing to sort a brain dump with: the step says so, and can wait
  await expect(page.getByRole("heading", { name: "Tell me what's on your mind" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Record" })).toBeHidden();
  await page.getByRole("button", { name: "Skip for now" }).click();

  // Without a calendar there is no plan to show, and the step goes on
  await expect(page.getByRole("heading", { name: "Your first plan" })).toBeVisible();
  await expect(page.getByText("I have no calendar to put a plan in yet")).toBeVisible();
  await page.getByRole("button", { name: "Continue" }).click();

  await expect(page.getByRole("heading", { name: "Three moments together" })).toBeVisible();
  await page.getByRole("switch", { name: "Evening wrap" }).click();
  await page.getByRole("button", { name: "Keep these" }).click();

  await expect(page.getByRole("heading", { name: "I ask before I act for you" })).toBeVisible();
  await page.getByRole("button", { name: "Continue" }).click();

  await expect(page.getByRole("heading", { name: "Let me browse from your home" })).toBeVisible();
  await page.getByRole("button", { name: "Skip for now" }).click();

  await expect(page.getByRole("heading", { name: "Keep a copy somewhere safe" })).toBeVisible();
  await page.getByRole("button", { name: "Open Today" }).click();
  await expect(page).toHaveURL("/today");

  await page.context().clearCookies();
  await page.goto("/settings/you");
  await page.getByRole("button", { name: "Use your passkey" }).click();
  await expect(page.getByLabel("Name", { exact: true })).toHaveValue("Robin");
});

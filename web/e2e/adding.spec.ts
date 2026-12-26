// Adding things (features §5): as typed, and with no network, each line once and in order when it is back.

import type { Page } from "@playwright/test";

import { expect, read, test } from "./journey";

/** What Jess has of what was added, the oldest first. */
const texts = async (jess: Page) =>
  (await read<{ text: string | null }[]>(jess, "/api/captures")).map(({ text }) => text).reverse();

test("you add lines with no network, and each arrives once, in order", async ({ jess }) => {
  // The app opens with no network once its service worker has it
  await jess.evaluate(async () => {
    await navigator.serviceWorker.ready;
  });
  const field = jess.getByRole("combobox", { name: "Add something" });
  await jess.getByRole("button", { name: "Add something" }).click();
  await field.fill("Meet May on Sunday Street");
  await field.press("Enter");
  await expect(field).toHaveValue("");
  await expect.poll(() => texts(jess)).toEqual(["Meet May on Sunday Street"]);

  const lines = Array.from({ length: 10 }, (_, i) => `Line ${String(i + 1)}`);
  await jess.context().setOffline(true);
  for (const line of lines) {
    await field.fill(line);
    await field.press("Enter");
  }
  await expect(jess.getByText("No network. I send these when it's back.")).toBeVisible();
  await expect(jess.getByText("Saved here")).toHaveCount(lines.length);

  await jess.reload();
  await expect(jess.getByLabel("10 waiting to go")).toBeVisible();
  await jess.context().setOffline(false);
  await expect(jess.getByLabel("10 waiting to go")).toBeHidden();
  await expect.poll(() => texts(jess)).toEqual(["Meet May on Sunday Street", ...lines]);
});

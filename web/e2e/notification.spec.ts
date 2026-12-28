// A reminder reaches a device with the app closed, and opens its card (features §22).

import { answerCard, expect, read, test, writeClosed } from "./journey";
import { addTask } from "./planning";
import { Push } from "./push";

const TITLE = "Call the bank about the rate";
// Jess refuses a moment in the past: long enough for the one request that sets it
const SOON_MS = 6000;

// The headless shell refuses notifications, allowed or not; the whole browser shows them
test.use({ channel: "chromium" });

test("a reminder comes to your device, and pressing it opens its card", async ({ jess }) => {
  const { key } = await read<{ key: string }>(jess, "/api/push");
  const push = await Push.in(jess, key);
  await jess.goto("/settings/notifications");
  const here = jess.getByRole("switch", { name: /^Notifications on this/ });
  await here.click();
  await expect(here).toBeChecked();

  const item = await addTask(jess, TITLE, 15);
  // The app is closed before the reminder is set, and Jess knows it: nothing is in front, so the device is pushed
  await jess.goto("about:blank");
  await writeClosed(jess, "PUT", "/api/push/in-front", { in_front: false });
  const at = new Date(Date.now() + SOON_MS).toISOString();
  await writeClosed(jess, "POST", `/api/items/${item}/reminders`, { when: { kind: "at", at } });
  await expect.poll(() => push.messages(), { timeout: 30_000 }).toHaveLength(1);
  const [message] = await push.messages();
  if (!message) throw new Error("Nothing came");
  expect(message.title).toBe(TITLE);

  // Pressed with the app open on another screen
  await jess.goto("/today");
  await expect(jess.getByRole("link", { name: /^Inbox/ }).first()).toBeVisible();
  await push.press(message);
  await expect(jess).toHaveURL(/\/inbox\?open=/);
  await expect(jess.getByRole("button", { name: /^Done/ }).first()).toBeVisible();

  // Opened signed out: its card comes after signing in
  await jess.context().clearCookies();
  await jess.goto(message.opens);
  await jess.getByRole("button", { name: "Use your passkey" }).click();
  await expect(jess).toHaveURL(/\/inbox\?open=/);
  await answerCard(jess.getByRole("button", { name: /^Done/ }).first());

  // Pressed again once it is answered
  await jess.goto(message.opens);
  await expect(jess.getByText("was answered already")).toBeVisible();
});

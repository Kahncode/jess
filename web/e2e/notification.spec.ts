// A reminder reaches a device with the app closed, and opens its card (features §22).

import { answerCard, expect, read, test, write } from "./journey";
import { Push } from "./push";

const TITLE = "Call the bank about the rate";
const SOON_MS = 3000;

test("a reminder comes to your device, and pressing it opens its card", async ({ jess }) => {
  const { key } = await read<{ key: string }>(jess, "/api/push");
  const push = await Push.in(jess, key);
  await jess.goto("/settings/notifications");
  const here = jess.getByRole("switch", { name: /^Notifications on this/ });
  await here.click();
  await expect(here).toBeChecked();

  const { value: item } = await write<{ value: { id: string } }>(jess, "POST", "/api/items", {
    title: TITLE,
  });
  const at = new Date(Date.now() + SOON_MS).toISOString();
  await write(jess, "POST", `/api/items/${item.id}/reminders`, { when: { kind: "at", at } });
  // The app is closed: nothing is in front, so the device is pushed
  await jess.goto("about:blank");
  await expect.poll(() => push.messages(), { timeout: 30_000 }).toHaveLength(1);
  const [message] = await push.messages();
  if (!message) throw new Error("Nothing came");
  expect(message.title).toBe(TITLE);

  // Pressed with the app open on another screen
  await jess.goto("/today");
  await expect(jess.getByRole("heading", { name: "Today" }).first()).toBeVisible();
  await push.press(message);
  await expect(jess).toHaveURL(/\/inbox\?open=/);
  await answerCard(jess.getByRole("button", { name: /^Done/ }).first());

  // Pressed again once it is answered
  await jess.goto(message.opens);
  await expect(jess.getByText("was answered already")).toBeVisible();
});

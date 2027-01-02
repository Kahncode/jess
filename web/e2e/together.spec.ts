// A task you do together (features §9a): Jess prepares its part, and at its time a notification opens its chat.

import { expect, read, test, writeClosed } from "./journey";
import { answers } from "./letters";
import { addTask, nextWeek, openAllDay, planningDesk, replan } from "./planning";
import { Push } from "./push";

const TITLE = "Write the workshop exercises";
const SAYS = "I drafted three exercises. Shall we shorten the second?";
const HOUR_MS = 3_600_000;
// Long enough for the one request that gives it its time
const SOON_MS = 6000;

const PREPARED = {
  how: "done",
  result: "The one-line pitch, then each explains the project of the other.",
  opening: { makes: "The exercises", says: SAYS, line: "Three exercises are drafted." },
};

// The headless shell refuses notifications, allowed or not; the whole browser shows them
test.use({ channel: "chromium" });

test("a task you do together opens its chat at its time, with my part ready", async ({
  jess,
  google,
  models,
}, { project }) => {
  test.setTimeout(180_000);
  const { key } = await read<{ key: string }>(jess, "/api/push");
  const push = await Push.in(jess, key);
  await jess.goto("/settings/notifications");
  const here = jess.getByRole("switch", { name: /^Notifications on this/ });
  await here.click();
  await expect(here).toBeChecked();

  // Planned next week: nothing to prepare yet
  await planningDesk(jess, google);
  const item = await addTask(jess, TITLE, 60, { owner: "together" });
  await replan(jess);
  const period = new URLSearchParams({
    starts_at: nextWeek(0, "00:00").toISOString(),
    ends_at: new Date(nextWeek(6, "00:00").getTime() + 24 * HOUR_MS).toISOString(),
  });
  const { blocks } = await read<{ blocks: { id: string; item_id: string }[] }>(
    jess,
    `/api/calendar/events?${period.toString()}`,
  );
  const block = blocks.find((each) => each.item_id === item)?.id;
  if (!block) throw new Error("It wasn't planned");
  const moveTo = (starts: number) =>
    writeClosed(jess, "POST", `/api/blocks/${block}/move`, {
      starts_at: new Date(starts).toISOString(),
      ends_at: new Date(starts + HOUR_MS).toISOString(),
    });

  await openAllDay(jess);

  // Within the hour: my part is prepared at once. Nothing more is answered, so a model called later would fail
  await models.setUp(jess);
  await models.next(answers(PREPARED));
  await moveTo(Date.now() + HOUR_MS);
  const isPrepared = async () =>
    (await read<{ log: { text: string | null }[] }>(jess, `/api/items/${item}`)).log.some(
      ({ text }) => text?.includes(PREPARED.result),
    );
  await expect.poll(isPrepared, { timeout: 45_000 }).toBe(true);

  // Moved again, its time comes with the app closed: one notification, for where it is now
  await jess.goto("about:blank");
  await writeClosed(jess, "PUT", "/api/push/in-front", { in_front: false });
  await moveTo(Date.now() + SOON_MS);
  await expect.poll(() => push.messages(), { timeout: 30_000 }).toHaveLength(1);
  const [message] = await push.messages();
  if (!message) throw new Error("Nothing came");
  expect(message.title).toBe(`Time for "${TITLE}"`);

  await jess.goto("/today");
  await expect(jess.getByRole("link", { name: /^Inbox/ }).first()).toBeVisible();
  await push.press(message);
  await expect(jess).toHaveURL(/\/chats\?open=/);
  // In the chat: the list of chats has its last words too
  await expect(jess.getByRole("paragraph").filter({ hasText: SAYS })).toBeVisible();
  if (project.name === "phone")
    await jess.getByRole("button", { name: PREPARED.opening.makes, exact: true }).click();
  const beside = jess.getByRole("complementary", { name: PREPARED.opening.makes });
  await expect(beside.getByText(PREPARED.result)).toBeVisible();
  await expect(beside.getByRole("button", { name: "Find another time" })).toBeVisible();
  await beside.getByRole("button", { name: "It's done" }).click();
  await expect(beside.getByText("Done.", { exact: true })).toBeVisible();
});

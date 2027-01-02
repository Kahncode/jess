// Chats (features §9b): the week planned by asking for it, a reply that goes on while the app is closed, and one undo.

import { expect, test } from "./journey";
import { addTask, collisions, PLANNED, planningDesk } from "./planning";

const TASKS = ["Write the report", "Compare suppliers", "Prepare the training"];
const ASKED = "Plan my week around the workshop.";
const REPLY = "Your week is planned. Everything fits around the workshop.";

test("you plan a week by chat, and undo it", async ({ jess, google, models }) => {
  test.setTimeout(120_000);
  const desk = await planningDesk(jess, google);
  await models.setUp(jess);
  await desk.meet("workshop1", "Workshop", 0, "09:00", "12:00");
  for (const title of TASKS) await addTask(jess, title, 60);
  await models.next({ calls: "plan_replan" }, { says: REPLY, held: true });

  await jess.goto("/today");
  await jess.getByRole("textbox", { name: "Ask Jess" }).fill(ASKED);
  await jess.getByRole("textbox", { name: "Ask Jess" }).press("Enter");
  await expect(jess).toHaveURL(/\/chats\?open=/);

  // The app opens again while the reply is still being written: it goes on
  const reply = jess.getByRole("paragraph");
  await expect(reply.filter({ hasText: "Your week is planned." })).toBeVisible(PLANNED);
  await expect(jess.getByRole("button", { name: "Stop" })).toBeVisible();
  await jess.reload();
  await expect(jess.getByRole("button", { name: "Stop" })).toBeVisible();
  await models.release();
  await expect(reply.filter({ hasText: REPLY })).toBeVisible();
  await expect(jess.getByText(ASKED).last()).toBeVisible();
  await expect(jess.getByRole("button", { name: "Stop" })).toBeHidden();

  const blocks = await desk.blocks();
  expect(blocks.map(({ title }) => title).sort()).toEqual([...TASKS].sort());
  expect(collisions(blocks, await desk.main())).toEqual([]);

  // One undo for all the reply did
  await jess.getByRole("button", { name: "Undo", exact: true }).click();
  await expect.poll(desk.blocks, PLANNED).toEqual([]);
});

// What doesn't fit (features §7, D86): a rule you allow an exception to, a task moved to next week, and the Inbox's
// cards about them, which close once they are settled in the Week.

import type { Page } from "@playwright/test";

import { expect, test, write } from "./journey";
import {
  addTask,
  collisions,
  nextWeek,
  openDay,
  PLANNED,
  planningDesk,
  replan,
  weekOf,
} from "./planning";

const ALLOWED = "Renew the passport";
const LATER = "Return the parcel";

/** Both only on Tuesday from 09:00 to 10:00, unless you say otherwise, and due that week. */
async function atTheCounter(jess: Page): Promise<void> {
  const tuesday = { on: weekOf(1)[1], ranges: [{ starts: "09:00", ends: "10:00" }] };
  const counter = { name: "Counter", hours: { weekly: [], dates: [tuesday] } };
  const { value } = await write<{ value: { id: string } }>(jess, "POST", "/api/windows", counter);
  for (const title of [ALLOWED, LATER]) {
    const id = await addTask(jess, title, 60, { due: weekOf(1)[4] });
    const hours = { windows: [value.id], strength: "ask_first" };
    await write(jess, "PUT", `/api/items/${id}/hours`, hours);
  }
}

const CARDS = [ALLOWED, LATER].map((title) => new RegExp(`"${title}" doesn't fit`));

test("you settle what doesn't fit in the Week, and its cards close", async ({ jess, google }, {
  project,
}) => {
  test.setTimeout(120_000);
  const desk = await planningDesk(jess, google);
  await desk.meet("training1", "Training", 1, "09:00", "10:00");
  await atTheCounter(jess);
  await replan(jess);
  await expect(jess.getByRole("heading", { name: "2 didn't fit" })).toBeVisible();
  expect(await desk.blocks()).toEqual([]);

  await jess.goto("/inbox");
  // Exactly: the card open there has a button "Allow…"
  if (project.name === "phone")
    await jess.getByRole("button", { name: "All", exact: true }).click();
  for (const name of CARDS) await expect(jess.getByRole("button", { name })).toBeVisible();

  await openDay(jess, 0);
  await jess.getByRole("button", { name: "2 didn't fit" }).click();
  const settle = (title: string) => jess.getByRole("group", { name: title });
  await settle(LATER).getByRole("button", { name: "Move to next week" }).click();
  await expect(settle(LATER)).toContainText("Moved to next week");
  await settle(ALLOWED)
    .getByRole("button", { name: /^Allow / })
    .click();
  await expect(settle(ALLOWED)).toContainText(/Planned .*, this once/, PLANNED);

  const blocks = await desk.blocks();
  expect(blocks.map(({ title }) => title)).toEqual([ALLOWED]);
  expect(blocks[0]?.ends.getTime()).toBeLessThanOrEqual(nextWeek(5, "00:00").getTime());
  expect(collisions(blocks, await desk.main())).toEqual([]);

  // The Inbox read again: empty, or on a card the worker raised meanwhile
  await jess.goto("/inbox");
  await expect(jess.getByText("Nothing needs you.").or(jess.locator(".inbox-item"))).toBeVisible();
  for (const text of CARDS) await expect(jess.getByText(text)).toHaveCount(0);
});

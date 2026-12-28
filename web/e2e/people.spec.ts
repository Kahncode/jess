// Whom a task is with (features §3, §16c, D140): their hours on their page, a task planned in those they share, and what
// happens once they share none.

import type { Page } from "@playwright/test";

import { expect, test, write } from "./journey";
import { addTask, clock, PLANNED, planningDesk, replan } from "./planning";

const TASK = "Check the numbers together";

/** Someone's page, and when they can be reached, each weekday, as you set it there. */
async function setHours(jess: Page, name: string, from: string, to: string): Promise<void> {
  await jess.goto(`/brain?open=${encodeURIComponent(`people/${name}.md`)}`);
  const hours = jess.getByRole("region", { name: `When ${name} can be reached` });
  await hours.getByRole("button", { name: `Change when ${name} can be reached` }).click();
  await hours.getByLabel("From").fill(from);
  await hours.getByLabel("To").fill(to);
  await hours.getByRole("button", { name: "Save" }).click();
  await expect(hours.getByText(`Mon to Fri, ${from} to ${to}`)).toBeVisible();
}

test("a task with two people is planned when both can be reached", async ({ jess, google }) => {
  test.setTimeout(180_000);
  const desk = await planningDesk(jess, google);
  for (const name of ["Marta", "Paul Berg"])
    await write(jess, "POST", "/api/brain/pages", { kind: "person", name, text: "" });
  await setHours(jess, "Marta", "10:00", "12:00");
  await setHours(jess, "Paul Berg", "11:00", "15:00");
  const page = `/projects/${await addTask(jess, TASK, 30)}`;

  await jess.goto(page);
  await jess.getByRole("button", { name: "More", exact: true }).click();
  await jess.getByRole("menuitem", { name: "Who it is with" }).click();
  const form = jess.getByRole("form", { name: "Who is it with?" });
  for (const name of ["Marta", "Paul Berg"]) {
    await form.getByRole("textbox", { name: "Add a person" }).fill(name.slice(0, 3));
    await form.getByRole("button", { name: `Add ${name}`, exact: true }).click();
  }
  await form.getByRole("switch", { name: "Plan it when they can be reached" }).click();
  await form.getByRole("button", { name: "Save" }).click();
  const facts = jess.getByRole("region", { name: "Facts" });
  await expect(facts).toContainText("Marta and Paul Berg");
  await expect(facts).toContainText("Weekdays, 11:00 to 12:00");

  await replan(jess);
  const [block, ...more] = await desk.blocks();
  if (!block) throw new Error("It isn't planned");
  expect(more).toEqual([]);
  expect(clock(block.starts) >= "11:00" && clock(block.ends) <= "12:00").toBe(true);

  // They share no time any more: it leaves the plan, and says why in the Week and on its page
  await setHours(jess, "Paul Berg", "14:00", "17:00");
  await replan(jess);
  expect(await desk.blocks()).toEqual([]);
  const why = "Marta and Paul Berg have no time in common";
  await expect(jess.getByText(`${why}, so I haven't planned it.`)).toBeVisible();
  await jess.goto(page);
  const card = jess.getByRole("region", { name: why });
  await expect(card).toContainText("Mon to Fri, 14:00 to 17:00");

  await card.getByRole("button", { name: "Plan it anyway" }).click();
  await expect(card).toBeHidden();
  await jess.getByRole("status").getByRole("button", { name: "Undo" }).click();
  await expect(card).toBeVisible();
  await card.getByRole("button", { name: "Plan it anyway" }).click();
  await expect(card).toBeHidden();
  await replan(jess);
  await expect.poll(async () => (await desk.blocks()).length, PLANNED).toBe(1);
});

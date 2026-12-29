// The weekly review (features §11): from its card in the Inbox to a week that is planned.

import { expect, test } from "./journey";
import { addTask, PLANNED, planningDesk, routineOf, runNow, untilOn } from "./planning";

const TASK = "Write the report";

test("a review goes from its card to a planned week", async ({ jess, google }) => {
  test.setTimeout(180_000);
  const desk = await planningDesk(jess, google);
  await addTask(jess, TASK, 60);
  // Tried first, which turns it on: only a run after that opens a review
  const routine = await routineOf(jess, "weekly_review");
  await runNow(jess, routine);
  await untilOn(jess, routine);
  await runNow(jess, routine);

  await jess.goto("/inbox");
  await jess.getByRole("button", { name: "Start the review" }).click(PLANNED);
  await expect(jess).toHaveURL("/review");
  // Nothing was planned last week and nothing is loose: it begins with the objectives
  await jess.getByRole("combobox", { name: "Add an objective" }).fill(TASK);
  await jess.getByRole("option", { name: TASK }).click();
  await expect(jess.getByRole("button", { name: `Keep ${TASK}` })).toHaveAttribute(
    "aria-pressed",
    "true",
  );

  // Left and come back to: it is where it was
  await jess.goto("/today");
  await jess.goto("/review");
  await expect(jess.getByRole("button", { name: `Keep ${TASK}` })).toBeVisible();

  // On a computer, the part of that name is in the list beside it too
  await jess.getByRole("button", { name: "Plan my week", exact: true }).last().click();
  await expect(jess.getByRole("heading", { name: /is planned$/ })).toBeVisible(PLANNED);
  await expect
    .poll(async () => (await desk.blocks()).map(({ title }) => title), PLANNED)
    .toEqual([TASK]);

  await jess.getByRole("button", { name: "Finish the review" }).click();
  await expect(jess.getByRole("group", { name: "That's the week." })).toBeVisible();
  await jess.goto("/inbox");
  await expect(jess.getByRole("heading", { name: "Inbox", exact: true })).toBeVisible();
  await expect(jess.getByText("Your weekly review is ready")).toHaveCount(0);
});

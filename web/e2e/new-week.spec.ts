// A new week (features §7): objectives chosen, one finished, then time moves on and the rest is suggested first.

import { expect, test } from "./journey";
import { nextWeek } from "./planning";

const [DONE, KEPT, LEFT] = ["Book the ferry", "Paint the fence", "Sort the photos"];

test("what you didn't finish is suggested first in a new week", async ({ jess }) => {
  await jess.goto("/week?tab=objectives");
  const field = jess.getByRole("combobox", { name: "Add an objective" });
  const list = jess.getByRole("group", { name: "Objectives", exact: true });
  for (const title of [DONE, KEPT, LEFT]) {
    await field.fill(title);
    await field.press("Enter");
    await expect(list.getByRole("button", { name: `Done: ${title}` })).toBeVisible();
  }
  const done = list.getByRole("button", { name: `Done: ${DONE}` });
  await done.click();
  await expect(done).toHaveAttribute("aria-pressed", "true");
  await expect(jess.getByRole("button", { name: "Objectives 1 of 3" })).toBeVisible();

  await jess.clock.install({ time: nextWeek(0, "09:00") });
  await jess.goto("/week?tab=objectives");
  const carried = jess.getByRole("region", { name: "Not done last week" });
  await expect(carried.getByRole("listitem")).toHaveCount(2);
  await expect(carried.getByText("2nd week")).toHaveCount(2);
  await expect(carried.getByText(DONE)).toHaveCount(0);

  await carried.getByRole("button", { name: `Keep ${LEFT}` }).click();
  await carried.getByRole("button", { name: "Keep the ticked ones" }).click();
  await expect(carried).toBeHidden();
  await expect(list.getByRole("button", { name: /^Done: / })).toHaveCount(1);
  await expect(list.getByRole("button", { name: `Done: ${KEPT}` })).toBeVisible();

  // What was left isn't suggested again
  await jess.reload();
  await expect(list.getByRole("button", { name: `Done: ${KEPT}` })).toBeVisible();
  await expect(carried).toHaveCount(0);
});

// A routine of your own (features §10, §17): made by hand from a script, broken at its first run and mended by itself,
// then started by what happens.

import { expect, test, write } from "./journey";
import { CHECKED, counts, keepEggs, PLAIN } from "./library";
import { addTask, PLANNED } from "./planning";

const MENDED = counts("int(given.text.split()[0])", {
  ...PLAIN,
  a_number_and_its_unit: 'assert run(Given(text="9 aaaa")).eggs == 9',
});

test("a routine's script that breaks is mended, and a task you finish starts it", async ({
  jess,
  models,
}) => {
  test.setTimeout(180_000);
  await models.setUp(jess);
  await keepEggs(jess, models);
  const task = await addTask(jess, "Feed the hens", 15);

  await jess.goto("/automations");
  await jess.getByRole("button", { name: "Add a routine" }).click();
  await jess.getByLabel("Name", { exact: true }).fill("Count the eggs");
  await jess.getByRole("button", { name: "When something happens" }).click();
  await jess.getByRole("button", { name: "Something I describe" }).click();
  await jess.getByRole("textbox", { name: "Which task" }).fill("hens");
  await jess.getByRole("button", { name: "Feed the hens" }).click();
  await jess.getByRole("button", { name: "A skill or a script" }).click();
  await jess.getByRole("button", { name: /^Eggs/ }).click();
  await jess.getByRole("textbox", { name: "Text" }).fill("12 eggs");
  await jess.getByRole("button", { name: "Save" }).click();

  // The script reads a number alone: the run breaks, and only what it was told of can mend it
  await models.next({ calls: "final_result", arguments: { files: MENDED } });
  await jess.getByRole("button", { name: "Try it now" }).click();
  const routine = jess.getByRole("region", { name: "Count the eggs" });
  await expect(routine.getByText("Fixed it, first try")).toBeVisible(CHECKED);
  await expect(routine.getByText("Tried once. Something for you")).toBeVisible(PLANNED);
  expect(await models.wasTold("12 eggs")).toBe(false);

  // It is on: the worker looks every 15 seconds at what happened
  await write(jess, "POST", `/api/items/${task}/complete`);
  await expect(routine.getByText("Something for you", { exact: true })).toBeVisible(PLANNED);
  await expect(routine.getByText("Broke", { exact: true })).toHaveCount(1);
});

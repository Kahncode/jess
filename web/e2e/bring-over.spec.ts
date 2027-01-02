// Bringing things over (features §4b): an export attached to a chat, its part gone through in the Inbox and kept, one
// undo for all of it, and the same export again, which has nothing new.

import type { Page } from "@playwright/test";

import { zipOf } from "./archive";
import { answerCard, expect, read, test } from "./journey";
import { PLANNED } from "./planning";

const ASKED = "I want to bring over my old task list.";
const REPLY = "Add its export here, and I go through it.";
const EXPORT = {
  name: "tidylist-export.zip",
  mimeType: "application/zip",
  buffer: zipOf({
    "tasks.csv": [
      "Name,Due,Status",
      "Fix the garden gate,2030-03-04,Open",
      "Compare boiler quotes,,Open",
      "Test task,,Open",
      "Pay the deposit,,Done",
      "",
    ].join("\n"),
  }),
};
// What the model says of it: one table, named as the list it is given names it (jess/commands/importing/tree.py)
const GROUPED = {
  calls: "final_result",
  arguments: {
    page: "An export of a task app: one list, tasks.csv.",
    parts: [{ kind: "tasks", title: "Open tasks", of: ["T1"] }],
    tables: [
      { of: ["T1"], columns: { title: "Name", due: "Due", status: "Status", done: ["Done"] } },
    ],
  },
};

async function bringOver(jess: Page): Promise<void> {
  await jess.getByLabel("Files to bring over").setInputFiles(EXPORT);
  await expect(jess.getByRole("textbox", { name: "Where does it come from?" })).toHaveValue(
    "Tidylist",
  );
  await jess.getByRole("button", { name: "Bring it over" }).click();
}

async function openTasks(jess: Page): Promise<string[]> {
  const { items } = await read<{ items: { title: string }[] }>(jess, "/api/items");
  return items.map(({ title }) => title).sort();
}

test("you bring an export over, keep a part of it, undo it, and add it again", async ({
  jess,
  models,
}, { project }) => {
  test.setTimeout(180_000);
  await models.setUp(jess);
  await models.next({ says: REPLY });
  await jess.goto("/today");
  await jess.getByRole("textbox", { name: "Ask Jess" }).fill(ASKED);
  await jess.getByRole("textbox", { name: "Ask Jess" }).press("Enter");
  await expect(jess.getByRole("paragraph").filter({ hasText: REPLY })).toBeVisible(PLANNED);
  const chat = jess.url();

  await models.next(GROUPED);
  await bringOver(jess);
  await expect(jess.getByText(EXPORT.name).last()).toBeVisible();
  // Its part, without opening the chat again
  if (project.name === "phone")
    await jess.getByRole("button", { name: "The parts" }).click(PLANNED);
  await expect(
    jess.getByRole("complementary", { name: "The parts" }).getByText("Waiting for you"),
  ).toBeVisible(PLANNED);
  await jess.getByRole("button", { name: "Open the first" }).click();

  await expect(jess.getByRole("heading", { name: "Add these 3 tasks?" })).toBeVisible();
  await jess.getByRole("button", { name: "Skip Test task" }).click();
  await expect(jess.getByRole("heading", { name: "Add these 2 tasks?" })).toBeVisible();
  await jess.getByText("1 left out").click();
  await expect(jess.getByText("Pay the deposit")).toBeVisible();
  await answerCard(jess.getByRole("button", { name: /^Add 2/ }));
  await expect
    .poll(() => openTasks(jess), PLANNED)
    .toEqual(["Compare boiler quotes", "Fix the garden gate"]);

  // One undo for the whole part
  await jess.getByRole("status").getByRole("button", { name: "Undo" }).click();
  await expect.poll(() => openTasks(jess), PLANNED).toEqual([]);

  // Its card is back as it was left: kept again, to add the same export after it
  await jess.goto(chat);
  if (project.name === "phone") await jess.getByRole("button", { name: "The parts" }).click();
  await jess.getByRole("button", { name: "Open the first" }).click();
  await expect(jess.getByRole("heading", { name: "Add these 2 tasks?" })).toBeVisible();
  await answerCard(jess.getByRole("button", { name: /^Add 2/ }));
  await expect.poll(() => openTasks(jess), PLANNED).toHaveLength(2);

  // Nothing is asked of a model this time: it is all known, what was skipped too
  await jess.goto(chat);
  await bringOver(jess);
  await expect(jess.getByText("Nothing is new in it since last time.")).toBeVisible(PLANNED);
});

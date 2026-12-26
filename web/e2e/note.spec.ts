// What Jess makes of a note (features §5): said out loud, sorted, and what is unclear answered in one tap.

import type { Page } from "@playwright/test";

import { expect, read, test } from "./journey";
import { addTask, PLANNED, planningDesk, replan } from "./planning";

const NOTE = "Write the quote this week. And the thing for Saturday.";
const QUOTE = "Write the quote";
const PARTY = "Get ready for the party";
const ASKED = "Is the thing for Saturday the party or the market?";
// What the model says of each: the first is clear, the second isn't (jess/commands/captures/interpreting.py)
const SURE = Object.fromEntries(
  ["what", "owner", "project", "labels", "due", "minutes", "place", "windows", "same_as"].map(
    (field) => [field, "clear"],
  ),
);
const THINGS = [
  {
    said: "Write the quote this week.",
    what: "task",
    title: QUOTE,
    minutes: 30,
    for_this_week: true,
    sure: SURE,
  },
  {
    said: "And the thing for Saturday.",
    what: "task",
    title: "The thing for Saturday",
    minutes: 30,
    sure: { ...SURE, what: "unclear" },
    questions: [
      {
        title: ASKED,
        options: [
          { label: "The party", what: "task", title: PARTY },
          { label: "The market", what: "task", title: "Go to the market" },
        ],
      },
    ],
  },
];

async function sayIt(jess: Page): Promise<void> {
  await jess.getByRole("button", { name: "Add something" }).click();
  const panel = jess.getByRole("dialog", { name: "Add" });
  await panel.getByRole("button", { name: "Record" }).click();
  await expect(panel.getByText("0:01")).toBeVisible();
  await panel.getByRole("button", { name: "Send" }).click();
}

/** The questions in the Inbox, by their titles. */
async function asked(jess: Page): Promise<string[]> {
  type Cards = Record<string, { kind: string; payload: { title: string } }[]>;
  const cards = Object.values(await read<Cards>(jess, "/api/decisions")).flat();
  return cards.filter(({ kind }) => kind === "captures.question").map((c) => c.payload.title);
}

test("you say a note, answer what is unclear, and what is for this week has a time", async ({
  jess,
  google,
  models,
}) => {
  test.setTimeout(180_000);
  const desk = await planningDesk(jess, google);
  await models.setUp(jess);
  // Nothing is planned by itself before a first plan
  await addTask(jess, "Compare suppliers", 60);
  await replan(jess);

  await models.hears(NOTE);
  await models.next({ calls: "final_result", arguments: { things: THINGS } });
  await jess.goto("/today");
  await sayIt(jess);
  // The worker writes it down, then sorts it
  await jess.getByRole("button", { name: `See ${NOTE}` }).click(PLANNED);

  await expect(jess.getByRole("heading", { name: "2 things from your note" })).toBeVisible();
  const question = jess.getByRole("region", { name: ASKED });
  await expect(question.getByRole("button", { name: "Later" })).toBeVisible();
  await expect(jess.getByRole("button", { name: `Change ${QUOTE}` })).toBeVisible();
  expect(await asked(jess)).toEqual([ASKED]);

  await question.getByRole("button", { name: "The party" }).click();
  await expect(jess.getByRole("button", { name: `Change ${PARTY}` })).toBeVisible();
  await expect(question).toBeHidden();
  await expect.poll(() => asked(jess)).toEqual([]);

  // Placed without a replan, as it is for this week
  const planned = async () => (await desk.blocks()).map(({ title }) => title);
  await expect.poll(planned, PLANNED).toContain(QUOTE);
  expect(await planned()).not.toContain(PARTY);
});

// A document you add (features §5b): Jess goes through it, you keep some of what it holds, and the task leads back to
// the words it came from. All invented.

import { expect, test } from "./journey";
import { PLANNED } from "./planning";

const NAME = "flat.txt";
const LEASE = "Please sign the lease before the new year.";
const MOVERS = "The movers ask for a deposit of 200.";
const WEATHER = "It rained all afternoon.";
const TEXT = ["Notes of our call about the flat.", LEASE, MOVERS, WEATHER].join("\n\n");

const answers = (topics: object[]) => ({ calls: "final_result", arguments: { topics } });
const topic = (at: number, summary: string, excerpt: string) => ({
  summary,
  first: at,
  last: at,
  excerpt,
});
// What a model says of it, step by step (jess/commands/going_through/steps.py)
const SAID = [
  answers([
    topic(1, "The lease", LEASE),
    topic(2, "The movers", MOVERS),
    topic(3, "Rain", WEATHER),
  ]),
  answers([
    { number: 0, kind: "your_task", title: "Sign the lease" },
    { number: 1, kind: "your_task", title: "Pay the movers" },
    { number: 2, kind: "nothing", title: "The rain" },
  ]),
  answers([{ number: 0, new_project: "The flat" }, { number: 1 }, { number: 2 }]),
];

test("you add a document, keep part of what it holds, and open the passage from the task", async ({
  jess,
  models,
}) => {
  test.setTimeout(120_000);
  await models.setUp(jess);
  await models.next(...SAID);

  await jess.getByRole("button", { name: "Add something" }).click();
  const panel = jess.getByRole("dialog", { name: "Add" });
  await panel
    .getByLabel("Files to attach")
    .setInputFiles({ name: NAME, mimeType: "text/plain", buffer: Buffer.from(TEXT) });
  await panel.getByRole("button", { name: `See ${NAME}` }).click(PLANNED);

  await expect(jess.getByRole("heading", { name: `2 things in "${NAME}"` })).toBeVisible();
  await expect(jess.getByRole("list", { name: "The flat" })).toContainText("Sign the lease");
  await expect(jess.getByText("1 topic with nothing to do")).toBeVisible();
  await jess.getByRole("button", { name: "Skip Pay the movers" }).click();
  await jess.getByRole("button", { name: "Keep 1" }).click();
  const added = jess.getByRole("list", { name: "Added" });
  await expect(added.getByRole("listitem")).toHaveCount(1);

  await added.getByRole("button", { name: "Change Sign the lease" }).click();
  const from = jess.getByRole("region", { name: "Where it comes from" });
  await expect(from.getByText(LEASE)).toBeVisible();
  await from.getByRole("link", { name: /^Open the passage/ }).click();

  await expect(jess.getByRole("heading", { name: NAME })).toBeVisible();
  const passage = jess.locator("mark");
  await expect(passage).toContainText(LEASE);
  await expect(passage).toBeInViewport();
  await expect(jess.getByRole("link", { name: `Download ${NAME}` })).toBeVisible();
});

// A decision (features §9b): a card of the Inbox, answered. The one here is real: a step a release added since you
// finished the onboarding.

import { answerCard, expect, STEPS, test } from "./journey";

test.use({ met: STEPS.filter((step) => step !== "backups") });

test("you answer a card, and it stays answered", async ({ jess }, { project }) => {
  await jess.goto("/inbox");
  const question = "Keep a copy of your backups somewhere safe?";
  if (project.name === "phone") await jess.getByRole("button", { name: "All" }).click();
  await jess.getByRole("button", { name: question }).click();
  const card = jess.getByRole("region", { name: question });
  await answerCard(card.getByRole("button", { name: "Skip for now" }));

  await expect(jess.getByRole("status").getByRole("button", { name: "Undo" })).toBeVisible();
  await jess.reload();
  // The Inbox as Jess has it now: empty, or on another card, as the worker raises its own when it gets to them
  const read = jess.getByText("Nothing needs you.").or(jess.locator(".inbox-item"));
  await expect(read).toBeVisible();
  await expect(jess.getByText(question)).toHaveCount(0);
});

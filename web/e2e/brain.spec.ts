// The Brain (features §16): what you write on a page is what Jess recalls in a chat, and what it works out there is
// yours once you confirm it.

import type { Page } from "@playwright/test";

import { expect, test, write } from "./journey";
import type { Models } from "./models";

const PRICE = "The second boiler company wants 3,150 for everything";
const FACT = "Answers fastest before 10:00";

/** A new chat, from the question to the reply, which takes these calls. */
async function ask(jess: Page, models: Models, question: string, tool: object, reply: string) {
  await models.next(tool as Parameters<Models["next"]>[0], { says: reply });
  await jess.goto("/today");
  await jess.getByRole("textbox", { name: "Ask Jess" }).fill(question);
  await jess.getByRole("textbox", { name: "Ask Jess" }).press("Enter");
  await expect(jess.getByRole("paragraph").filter({ hasText: reply })).toBeVisible();
}

test("Jess recalls the page you edited, and you confirm what it worked out", async ({
  jess,
  models,
}) => {
  await models.setUp(jess);
  const note = { kind: "note", name: "Boiler prices", text: "No quote yet." };
  await write(jess, "POST", "/api/brain/pages", note);
  await jess.goto(`/brain?open=${encodeURIComponent("notes/Boiler prices.md")}`);
  await jess.getByRole("button", { name: "Edit" }).click();
  await jess.getByRole("textbox", { name: "Boiler prices" }).fill(PRICE);
  await jess.getByRole("button", { name: "Save" }).click();
  // On the page, not in the form, which stays until the save is answered: leaving sooner would cut it short
  await expect(jess.getByRole("paragraph").filter({ hasText: PRICE })).toBeVisible();

  expect(await models.wasTold(PRICE)).toBe(false);
  const read = { calls: "brain_read", arguments: { page: "Boiler prices" } };
  await ask(jess, models, "What did the second company ask?", read, "They want 3,150.");
  expect(await models.wasTold(PRICE)).toBe(true);

  const fact = { kind: "person", name: "Marta", text: FACT, source: "9 replies" };
  const remember = { calls: "brain_remember", arguments: fact };
  await ask(jess, models, "When does Marta answer?", remember, "Before 10:00, most often.");
  await jess.goto(`/brain?open=${encodeURIComponent("people/Marta.md")}`);
  const facts = jess.getByRole("region", { name: "Facts" });
  await expect(facts).toContainText("Worked out from 9 replies");
  await facts.getByRole("button", { name: `Confirm: ${FACT}` }).click();
  await expect(facts).toContainText("You said so");
  await jess.reload();
  await expect(facts).toContainText("You said so");
  await expect(facts.getByRole("button", { name: "Confirm" })).toHaveCount(0);
});

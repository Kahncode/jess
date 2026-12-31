// The Inbox gone through in one chat (features §9b): opened on a card, talked about, and answered one after the other.
// The cards are real: steps a release added since you finished the onboarding.

import { answerCard, expect, STEPS, test } from "./journey";

const ADDED = ["trust", "backups"];
const REPLY = "It costs nothing until you turn it on.";

test.use({ met: STEPS.filter((step) => !ADDED.includes(step)) });

test("you talk about a card, answer it there, and the next one comes", async ({ jess, models }, {
  project,
}) => {
  await models.setUp(jess);
  await jess.goto("/inbox");
  const card = jess.locator(".inbox-pane").getByRole("region").first();
  const first = await card.getByRole("heading").first().innerText();
  await jess.getByRole("button", { name: /^Talk about it/ }).click();
  await expect(jess).toHaveURL(/\/chats\?open=/);
  const talk = jess.url();

  // No model was asked anything: one would have failed, with nothing to say
  const inHand = jess.locator(".talk").getByRole("region", { name: first });
  await expect(inHand).toBeVisible();
  await models.next({ says: REPLY });
  await jess.getByRole("textbox", { name: "Reply" }).fill("What does it cost?");
  await jess.getByRole("textbox", { name: "Reply" }).press("Enter");
  await expect(jess.getByText(REPLY)).toBeVisible();
  expect(await models.wasTold(first)).toBe(true);
  await expect(inHand).toBeVisible();

  await answerCard(inHand.getByRole("button", { name: "Skip for now" }));
  await expect(jess.getByText(/^Next in your Inbox: /)).toBeVisible();
  if (project.name === "phone")
    await jess.getByRole("button", { name: "In your Inbox", exact: true }).click();
  const beside = jess.getByRole("complementary", { name: "In your Inbox" });
  await expect(beside.getByText("Answered")).toBeVisible();
  await expect(beside.getByText("Now")).toBeVisible();

  // Undo, wherever it is given, brings the card back to both places
  await jess.getByRole("button", { name: "Undo", exact: true }).click();
  await expect(beside.getByText("Answered")).toHaveCount(0);
  await jess.goto("/inbox");
  if (project.name === "phone") await jess.getByRole("button", { name: "All" }).click();
  await jess.getByRole("button", { name: first }).click();
  await jess.getByRole("button", { name: /^Talk about it/ }).click();
  await expect(jess).toHaveURL(talk);
});

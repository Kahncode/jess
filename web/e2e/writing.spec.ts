// How you write (features §14, D145): the interview left halfway and taken up again, saved by one yes, then the page
// changed by hand, which nothing typed leaves without asking.

import { expect, test } from "./journey";

const QUESTION = "How do you greet a client?";
const PROPOSED = "Hi and the first name.";

test("you say how you write, and shape it", async ({ jess, models }, { project }) => {
  await models.setUp(jess);
  const card = {
    template: "choose",
    title: QUESTION,
    options: [
      { key: "hi", label: "Hi and the first name" },
      { key: "dear", label: "Dear and the name" },
    ],
  };
  await models.next(
    { calls: "writing_ask", arguments: { topic: "greeting", card } },
    { calls: "writing_propose", arguments: { parts: [{ name: "Everywhere", text: PROPOSED }] } },
    { says: "It waits for your yes." },
  );

  await jess.goto("/settings/how-you-write");
  await jess.getByRole("button", { name: "Start" }).click();
  await expect(jess).toHaveURL(/\/chats\?open=/);
  await expect(jess.getByRole("heading", { name: QUESTION })).toBeVisible();

  // Closed halfway, it opens where it was
  await jess.goto("/settings/how-you-write");
  await jess.getByRole("button", { name: "Go on with the interview" }).click();
  await expect(jess.getByText("Question 1 of about 10.")).toBeVisible();
  await jess.getByRole("button", { name: "Hi and the first name" }).click();
  // On a computer, the list of chats shows it too
  await expect(jess.locator(".talk-lines").getByText("It waits for your yes.")).toBeVisible();
  if (project.name === "phone")
    await jess.getByRole("button", { name: "How you write", exact: true }).click();
  await expect(jess.getByRole("heading", { name: "So far" })).toBeVisible();
  await jess.getByRole("button", { name: "Save", exact: true }).click();

  await expect(async () => {
    await jess.goto("/settings/how-you-write");
    await expect(jess.getByRole("textbox", { name: "Everywhere" })).toHaveValue(PROPOSED, {
      timeout: 2000,
    });
  }).toPass({ timeout: 20_000 });

  await jess.getByRole("button", { name: "Add a place or an audience" }).click();
  await jess.getByLabel("Its name").fill("Friends");
  await jess.getByLabel("Where", { exact: true }).selectOption({ label: "WhatsApp" });
  await jess.getByRole("button", { name: "Add it" }).click();
  await jess.getByRole("textbox", { name: "Friends" }).fill("One line, no signature.");

  await jess.getByRole("link", { name: "Projects" }).click();
  await jess.getByRole("button", { name: "Stay here" }).click();
  await jess.getByRole("button", { name: "Save", exact: true }).click();
  await expect(jess.getByRole("button", { name: "Save", exact: true })).toBeDisabled();
  await jess.reload();
  await expect(jess.getByRole("textbox", { name: "Friends" })).toHaveValue(
    "One line, no signature.",
  );
});

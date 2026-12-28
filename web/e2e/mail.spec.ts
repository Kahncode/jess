// An email someone expects an answer to (features §14, §18): Jess asks whether to write the reply, you change it from its
// card, and it leaves after your yes alone. Gmail is the fake one.

import { answerCard, expect, test } from "./journey";
import { draftId, emailArrives, openCard, SENDING, writes } from "./letters";
import { PLANNED } from "./planning";

const EMAIL = {
  sender: "Ada Example <ada@example.com>",
  subject: "The floor",
  text: "Can you come on Monday to see the floor?",
};

test("Jess writes the reply someone expects, you change it, and it leaves after your yes", async ({
  jess,
  google,
  models,
}, { project }) => {
  test.setTimeout(180_000);
  const { thread } = await emailArrives({ jess, google, models }, EMAIL);

  // Asked first: nothing is written before your yes
  await jess.goto("/inbox");
  await openCard(jess, project.name, "Write a reply to Ada Example");
  await expect(
    jess.getByRole("heading", { name: "Write a reply to Ada Example?" }).last(),
  ).toBeVisible();
  expect(await google.drafts()).toEqual([]);
  await models.next(...writes("Monday works. See you there."));
  const asked = jess.getByRole("region", { name: "Write a reply to Ada Example?" });
  await answerCard(asked.getByRole("button", { name: /^Yes, write it/ }));

  await openCard(jess, project.name, "Reply to ada@example.com");
  const card = jess.getByRole("region", { name: `Approval: ${SENDING}` });
  await expect(card.getByText("Monday works. See you there.")).toBeVisible();
  await expect(card.getByText("ada@example.com").first()).toBeVisible();
  await expect(card.getByText("Re: The floor")).toBeVisible();
  await expect(jess.getByRole("heading", { name: "What you answer" })).toBeVisible();
  await expect(jess.getByText(EMAIL.text)).toBeVisible();

  // Changed in its place, on the card and in Gmail
  const change = "Say Tuesday at ten instead";
  await models.next(
    { calls: "mail_write", arguments: { say: change, draft_id: await draftId(jess) } },
    ...writes("Tuesday at ten suits me better."),
    { says: "It says Tuesday at ten now." },
  );
  await card.getByRole("button", { name: /^Change it(?! this way)/ }).click();
  await jess.getByRole("textbox", { name: "What should change?" }).fill(change);
  await jess.getByRole("button", { name: "Change it this way" }).click();
  await expect(card.getByText("Tuesday at ten suits me better.")).toBeVisible(PLANNED);
  await expect(card.getByText("Monday works. See you there.")).toHaveCount(0);
  await expect(jess.getByText("I changed it, here and in Gmail.")).toBeVisible();
  const reply = {
    thread,
    to: "ada@example.com",
    subject: "Re: The floor",
    text: "Tuesday at ten suits me better.",
  };
  expect(await google.drafts()).toEqual([reply]);
  expect(await google.sent()).toEqual([]);

  // Your yes, then ten seconds to take it back
  await answerCard(card.getByRole("button", { name: /^Send it/ }));
  await expect(card).toBeHidden();
  await expect.poll(() => google.sent(), PLANNED).toEqual([reply]);
  await expect.poll(() => google.drafts(), PLANNED).toEqual([]);
});

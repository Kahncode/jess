// An email someone expects an answer to (features §14, §18): Jess asks whether to write the reply, you change it from its
// card, and it leaves after your yes alone. Gmail is the fake one.

import type { Page } from "@playwright/test";

import { connect } from "./connect";
import { expect, read, test, write } from "./journey";
import { PLANNED } from "./planning";

const EMAIL = {
  sender: "Ada Example <ada@example.com>",
  subject: "The floor",
  text: "Can you come on Monday to see the floor?",
};
const SENDING = "Send this email";

/** What a model answers in its one typed answer. */
const answers = (given: object) => ({ calls: "final_result", arguments: given });
/** A reply is written, then its address, one you never wrote to, is looked at beside the name it goes to. */
const writes = (text: string) => [
  answers({ subject: "", text, to_everyone: false }),
  answers({ name_fits: true, company_fits: true }),
];

/** The draft on the card to send: what a model finds in the words that ask to change it. */
async function draftId(jess: Page): Promise<string> {
  interface Card {
    beside: { message?: { draft_id: string | null } | null } | null;
  }
  const inbox = await read<Record<"today" | "this_week" | "no_rush", Card[]>>(
    jess,
    "/api/decisions",
  );
  const cards = [...inbox.today, ...inbox.this_week, ...inbox.no_rush];
  const id = cards.map(({ beside }) => beside?.message?.draft_id).find(Boolean);
  if (!id) throw new Error("No card has a draft");
  return id;
}

test("Jess writes the reply someone expects, you change it, and it leaves after your yes", async ({
  jess,
  google,
  models,
}, { project }) => {
  test.setTimeout(180_000);
  // There before the first read, which is right after the sign-in: the next one is 90 seconds later
  const thread = await google.receiveEmail(EMAIL);
  await models.setUp(jess);
  await models.next(answers({ emails: [{ number: 0, needs_user: true, calls_for: ["reply"] }] }));
  const connection = await connect(jess, undefined, { on: true, send: true });
  await write(jess, "POST", `${connection}/test`);
  const isRead = async () => {
    const [account] = await read<{ mail: { last_read_at: string | null } }[]>(
      jess,
      "/api/connections",
    );
    return account?.mail.last_read_at ?? null;
  };
  await expect.poll(isRead, PLANNED).not.toBeNull();
  await write(jess, "POST", "/api/automations/routines/mail.sort/run-now");

  /** Open the card with this title. On a phone, the list of them is behind All. */
  const open = async (title: string) => {
    if (project.name === "phone") await jess.getByRole("button", { name: "All" }).click();
    const row = jess.getByRole("button", { name: new RegExp(`^${title}`) });
    await expect(row).toBeVisible(PLANNED);
    await row.click();
  };

  // Asked first: nothing is written before your yes
  await jess.goto("/inbox");
  await open("Write a reply to Ada Example");
  await expect(
    jess.getByRole("heading", { name: "Write a reply to Ada Example?" }).last(),
  ).toBeVisible();
  expect(await google.drafts()).toEqual([]);
  await models.next(...writes("Monday works. See you there."));
  await jess.getByRole("button", { name: /^Yes, write it/ }).click();

  await open("Reply to ada@example.com");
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
  await card.getByRole("button", { name: /^Send it/ }).click();
  await expect(card).toBeHidden();
  await expect.poll(() => google.sent(), PLANNED).toEqual([reply]);
  await expect.poll(() => google.drafts(), PLANNED).toEqual([]);
});

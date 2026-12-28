// A whole thread (features §13, §14, §18): an email is answered with your yes, nobody answers back, and a week later
// Jess asks whether to ask again. Nothing leaves Gmail but what a card showed and you said yes to. Gmail is the fake one.

import type { Page } from "@playwright/test";

import { answerCard, expect, read, test, write } from "./journey";
import {
  answers,
  cardTitles,
  emailArrives,
  openCard,
  passDays,
  readMail,
  SENDING,
  writes,
} from "./letters";
import { PLANNED } from "./planning";

const EMAIL = {
  sender: "Ada Example <ada@example.com>",
  subject: "The floor",
  text: "Can you come on Monday to see the floor?",
};
const REPLY = "Monday works. Can you send me the plan before then?";
const ASKS_AGAIN = "Did you have time to look for the plan?";
const DAY = 24 * 60 * 60 * 1000;

interface Automation {
  routine: string | null;
  follow_id: string | null;
  next_at: string | null;
  runs: { id: string; status: string; result: string | null; finished_at: string | null }[];
}

const automations = (jess: Page) => read<Automation[]>(jess, "/api/automations");

/** Following up on emails runs now, not within 15 minutes. How its run ended: `progress` when it began something. */
async function followUp(jess: Page): Promise<string | undefined> {
  const ended = async () => {
    const routine = (await automations(jess)).find((each) => each.routine === "mail.follow_up");
    return routine?.runs.find((run) => run.finished_at);
  };
  const before = (await ended())?.id;
  await write(jess, "POST", "/api/automations/routines/mail.follow_up/run-now");
  // The worker runs no routine that calls a model in its first two minutes: this journey may be the stack's first
  const id = async () => (await ended())?.id;
  await expect.poll(id, { timeout: 150_000 }).not.toBe(before);
  const run = await ended();
  return run?.result ?? run?.status;
}

/** When Jess asks again, of the one thread it follows. NaN, neither before nor after any time: it follows none. */
async function asksAgainAt(jess: Page): Promise<number> {
  const [followed] = (await automations(jess)).filter((each) => each.follow_id);
  return Date.parse(followed?.next_at ?? "");
}

test("nobody answers your reply, and a week later Jess asks to ask again", async ({
  jess,
  google,
  models,
}, { project }) => {
  test.setTimeout(420_000);
  const { thread, connection } = await emailArrives({ jess, google, models }, EMAIL);
  const card = jess.getByRole("region", { name: `Approval: ${SENDING}` });
  const asked = jess.getByRole("region", { name: "Write a reply to Ada Example?" });

  // Answered, with your yes
  await jess.goto("/inbox");
  await openCard(jess, project.name, "Write a reply to Ada Example");
  await models.next(...writes(REPLY));
  await answerCard(asked.getByRole("button", { name: /^Yes, write it/ }));
  await openCard(jess, project.name, "Reply to ada@example.com");
  await expect(card.getByText(REPLY)).toBeVisible();
  expect(await google.sent()).toEqual([]);
  await answerCard(card.getByRole("button", { name: /^Send it/ }));
  const reply = { thread, to: "ada@example.com", subject: "Re: The floor", text: REPLY };
  await expect.poll(() => google.sent(), PLANNED).toEqual([reply]);

  // It asks for something, so its thread is followed, for a week as nobody knows how fast Ada answers
  await readMail(jess, connection);
  await models.next(answers({ emails: [{ number: 0, waits_for_answer: true }] }));
  expect(await followUp(jess)).toBe("progress");
  await expect.poll(() => asksAgainAt(jess), PLANNED).toBeGreaterThan(Date.now() + 6 * DAY);
  await jess.goto("/automations");
  await jess.getByRole("button", { name: /^Re: The floor/ }).click();
  await expect(jess.getByText(/^Waits for an answer\. If none comes/)).toBeVisible();

  // Too early to ask again: the run that would have begun to write finds nothing to do
  expect(["silent", "skipped"]).toContain(await followUp(jess));
  expect(await google.drafts()).toEqual([]);
  expect(await cardTitles(jess)).not.toContain("Ask ada@example.com again");

  await passDays(google, 8);
  expect(await asksAgainAt(jess)).toBeLessThan(Date.now());
  await models.next(...writes(ASKS_AGAIN));
  expect(await followUp(jess)).toBe("progress");
  await jess.goto("/inbox");
  await openCard(jess, project.name, "Ask ada@example.com again");
  await expect(card.getByText(ASKS_AGAIN)).toBeVisible();
  await expect(card.getByText("ada@example.com").first()).toBeVisible();
  await expect(card.getByText("Re: The floor")).toBeVisible();
  await expect(card.getByRole("button", { name: /^Wait a week/ })).toBeVisible();
  const again = { ...reply, text: ASKS_AGAIN };
  expect(await google.drafts()).toEqual([again]);
  expect(await google.sent()).toEqual([reply]);

  // Your second yes, and nothing else ever left
  await answerCard(card.getByRole("button", { name: /^Send it/ }));
  await expect(card).toBeHidden();
  await expect.poll(() => google.sent(), PLANNED).toEqual([reply, again]);
  await expect.poll(() => google.drafts(), PLANNED).toEqual([]);
  expect(await google.sent()).toEqual([reply, again]);
});

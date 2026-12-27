// What the journeys about mail start from: an email that Jess read and sorted, the Inbox's cards, and days that go by.
// Gmail is the fake one. All invented.

import type { Page } from "@playwright/test";

import { connect } from "./connect";
import type { Google } from "./google";
import { expect, read, write } from "./journey";
import type { Models } from "./models";
import { PLANNED } from "./planning";
import { ageMail } from "./stack";

/** What the approval of an email is called. */
export const SENDING = "Send this email";

/** What a model answers in its one typed answer. */
export const answers = (given: object) => ({ calls: "final_result", arguments: given });
/** An email is written, then its address, one you never wrote to yourself, is looked at beside the name it goes to. */
export const writes = (text: string) => [
  answers({ subject: "", text, to_everyone: false }),
  answers({ name_fits: true, company_fits: true }),
];

interface Card {
  payload: { title: string };
  beside: { message?: { draft_id: string | null } | null } | null;
}

/** Every open card of the Inbox. */
async function cards(jess: Page): Promise<Card[]> {
  const inbox = await read<Record<"today" | "this_week" | "no_rush", Card[]>>(
    jess,
    "/api/decisions",
  );
  return [...inbox.today, ...inbox.this_week, ...inbox.no_rush];
}

export const cardTitles = async (jess: Page) =>
  (await cards(jess)).map(({ payload }) => payload.title);

/** The draft on the card to send: what a model finds in the words that ask to change it. */
export async function draftId(jess: Page): Promise<string> {
  const id = (await cards(jess)).map(({ beside }) => beside?.message?.draft_id).find(Boolean);
  if (!id) throw new Error("No card has a draft");
  return id;
}

/** Open the card with this title, from the Inbox. On a phone, the list of them is behind All. */
export async function openCard(jess: Page, project: string, title: string): Promise<void> {
  if (project === "phone") await jess.getByRole("button", { name: "All" }).click();
  const row = jess.getByRole("button", { name: new RegExp(`^${title}`) });
  await expect(row).toBeVisible(PLANNED);
  await row.click();
}

// A read under way as you ask leaves the next one to its time, 90 seconds later
const READ = { timeout: 120_000 };

/** The mailbox is read now, not 90 seconds after its last read, as when you test the account. Waits for a read since `from`. */
export async function readMail(jess: Page, connection: string, from = Date.now()): Promise<void> {
  await write(jess, "POST", `${connection}/test`);
  const lastRead = async () => {
    const [account] = await read<{ mail: { last_read_at: string | null } }[]>(
      jess,
      "/api/connections",
    );
    return Date.parse(account?.mail.last_read_at ?? "") || 0;
  };
  await expect.poll(lastRead, READ).toBeGreaterThan(from);
}

/** An email that expects a reply, in a mailbox Jess may send from, read and being sorted. */
export async function emailArrives(
  { jess, google, models }: { jess: Page; google: Google; models: Models },
  email: { sender: string; subject: string; text: string },
): Promise<{ thread: string; connection: string }> {
  const thread = await google.receiveEmail(email);
  await models.setUp(jess);
  await models.next(answers({ emails: [{ number: 0, needs_user: true, calls_for: ["reply"] }] }));
  const connection = await connect(jess, undefined, { on: true, send: true });
  // Whichever read is the first has it
  await readMail(jess, connection, 0);
  await write(jess, "POST", "/api/automations/routines/mail.sort/run-now");
  return { thread, connection };
}

/** Days go by with no new email. Jess's clock is real, so it is the past that gets older: in Gmail, and in Jess. */
export async function passDays(google: Google, days: number): Promise<void> {
  await google.ageEmails(days);
  ageMail(days);
}

// What Jess does to your own events (features §9, §9b): what is only yours at once, with an undo; what reaches others
// after your yes; and your yes is for what you saw, so an event edited since is asked again.

import type { Page } from "@playwright/test";

import { connectAndTest } from "./connect";
import { type Google, lasting } from "./google";
import { answerCard, expect, read, test } from "./journey";
import type { Models } from "./models";
import { clock, MAIN, nextWeek, PLANNED, weekOf } from "./planning";

const ACCOUNT = "2001";
const GUESTS = {
  attendees: [{ email: MAIN.id }, { email: "sam@example.org" }],
};
const TICK = /^Don't ask again to move events with guests/;

const putEvent = (google: Google, id: string, summary: string, day: number, more: object = {}) => {
  const times = lasting(nextWeek(day, "14:00"), nextWeek(day, "15:00"));
  return google.putEvent(MAIN.id, id, { summary, ...times, ...more }, ACCOUNT);
};

/** When it starts at Google, or that it isn't there. */
const startsAt = async (google: Google, id: string) => {
  const event = (await google.events(MAIN.id, ACCOUNT)).find((each) => each.id === id);
  return event ? clock(event.starts) : "gone";
};

/** The ids of next week's events in Jess, by title: what a model would read with calendar_read. */
async function eventIds(jess: Page): Promise<Record<string, string>> {
  const [first = "", last = ""] = [weekOf(1)[0], weekOf(2)[0]];
  const period = new URLSearchParams({
    starts_at: new Date(`${first}T00:00:00`).toISOString(),
    ends_at: new Date(`${last}T00:00:00`).toISOString(),
  });
  const { events } = await read<{ events: { id: string; title: string }[] }>(
    jess,
    `/api/calendar/events?${period.toString()}`,
  );
  return Object.fromEntries(events.map(({ id, title }) => [title, id]));
}

/** Ask in a new chat, whose model calls this tool, then says so. `checked`: the safety checker is asked, and agrees. */
async function ask(
  jess: Page,
  models: Models,
  words: string,
  call: { calls: string; arguments: object },
  reply: string,
  { checked = false } = {},
): Promise<void> {
  const agrees = { calls: "final_result", arguments: { as_asked: true, probability: 0.98 } };
  await models.next(call, ...(checked ? [agrees] : []), { says: reply });
  await jess.goto("/today");
  await jess.getByRole("textbox", { name: "Ask Jess" }).fill(words);
  await jess.getByRole("textbox", { name: "Ask Jess" }).press("Enter");
  // The list of chats has it too
  await expect(jess.getByRole("paragraph").filter({ hasText: reply })).toBeVisible();
}

test("Jess moves your events: alone at once, with guests after your yes, and asks again when one changed", async ({
  jess,
  google,
  models,
}, { project }) => {
  test.setTimeout(180_000);
  await google.addAccount(ACCOUNT, [MAIN]);
  await putEvent(google, "dentist", "Dentist", 0);
  await putEvent(google, "review", "Project review", 1, GUESTS);
  await putEvent(google, "kickoff", "Kick-off", 2, GUESTS);
  await putEvent(google, "lunch", "Team lunch", 3, GUESTS);
  await connectAndTest(jess, ACCOUNT);
  await models.setUp(jess);
  // They are read right after the test
  await expect.poll(async () => Object.keys(await eventIds(jess)).length, PLANNED).toBe(4);
  const ids = await eventIds(jess);
  const move = (title: string, day: number) => ({
    calls: "event_move",
    arguments: { event_id: ids[title], starts_at: nextWeek(day, "16:00").toISOString() },
  });
  // On a phone, what waits for your yes has its own side of the chat, which is there only then
  const waiting = jess
    .getByRole("button", { name: "For your yes" })
    .or(jess.getByRole("region", { name: /^Approval: / }));
  const approval = async (title: string) => {
    if (project.name === "phone") await jess.getByRole("button", { name: "For your yes" }).click();
    return jess.getByRole("region", { name: `Approval: ${title}` });
  };

  // Yours alone: done, and one undo puts it back
  await ask(jess, models, "Move the dentist to 16:00.", move("Dentist", 0), "The dentist moved.");
  expect(await startsAt(google, "dentist")).toBe("16:00");
  await expect(waiting).toHaveCount(0);
  await jess.getByRole("button", { name: "Undo", exact: true }).click();
  await expect.poll(() => startsAt(google, "dentist")).toBe("14:00");

  // With guests: nothing before your yes, which can also say not to ask again
  await ask(
    jess,
    models,
    "Move the review to 16:00.",
    move("Project review", 1),
    "It needs a yes.",
  );
  const card = await approval('Move "Project review"');
  await expect(card.getByText("sam@example.org")).toBeVisible();
  expect(await startsAt(google, "review")).toBe("14:00");
  await card.getByRole("checkbox", { name: TICK }).check();
  await answerCard(card.getByRole("button", { name: "Move it" }));
  await expect(card).toBeHidden();
  // Ten seconds to take it back come first
  await expect.poll(() => startsAt(google, "review"), PLANNED).toBe("16:00");

  // The next one: no card
  const next = { checked: true };
  await ask(jess, models, "Move the kick-off to 16:00.", move("Kick-off", 2), "It moved.", next);
  expect(await startsAt(google, "kickoff")).toBe("16:00");
  await expect(waiting).toHaveCount(0);

  // Another action still asks. The event is edited in Google after the yes: nothing is done, and a new card says why
  const cancel = { calls: "event_cancel", arguments: { event_id: ids["Team lunch"] } };
  await ask(jess, models, "Cancel the team lunch.", cancel, "That needs a yes too.");
  const canceling = await approval('Cancel "Team lunch"');
  await answerCard(canceling.getByRole("button", { name: "Cancel the event" }));
  await expect(canceling).toBeHidden();
  await google.moveEvent(MAIN.id, "lunch", nextWeek(3, "12:00"), nextWeek(3, "13:00"), ACCOUNT);
  await jess
    .getByRole("link", { name: /^Inbox/ })
    .first()
    .click();
  if (project.name === "phone") await jess.getByRole("button", { name: "All" }).click();
  const again = jess.getByRole("button", { name: /^Cancel "Team lunch" Changed: / });
  await expect(again).toBeVisible(PLANNED);
  await again.click();
  await expect(canceling.getByText(/14:00.*12:00/)).toBeVisible();
  expect(await startsAt(google, "lunch")).toBe("12:00");
});

// The Week (features §19b): three Google accounts in one week, in Google's colors, then a calendar that stops answering.

import { connect } from "./connect";
import { expect, openWeek, showDays, test, write } from "./journey";

// The worker looks for accounts to read every 15 seconds, then reads the calendars
const READ = { timeout: 45_000 };

/** An account's one calendar, as Google lists it. */
const calendar = (id: string, name: string, color: string) => ({
  id,
  summary: id,
  summaryOverride: name,
  backgroundColor: color,
  accessRole: "owner",
  primary: true,
});

test("three accounts share one week, and one that stops answering is named", async ({
  jess,
  google,
}, { project }) => {
  // Two reads by the worker, one after the other
  test.setTimeout(150_000);
  const accounts = [
    { id: "2001", at: "robin@home.example", name: "Home", color: "#0b8043", event: "Dentist" },
    { id: "2002", at: "robin@work.example", name: "Work", color: "#039be5", event: "Standup" },
    { id: "2003", at: "robin@client.example", name: "Client", color: "#f4511e", event: "Kickoff" },
  ];
  // Hours of today where the browser is, whatever the time it runs at
  const time = async (hour: number) => ({
    dateTime: await jess.evaluate(
      (at) => new Date(new Date().setHours(at, 0, 0, 0)).toJSON(),
      hour,
    ),
  });
  let work = "";
  for (const [n, { id, at, name, color, event }] of accounts.entries()) {
    await google.addAccount(id, [calendar(at, name, color)]);
    const content = { summary: event, description: "<b>Bring the card</b>" };
    const times = { start: await time(9 + n), end: await time(10 + n) };
    await google.putEvent("primary", `event${id}`, { ...content, ...times }, id);
    const connection = await connect(jess, id);
    if (name === "Work") work = connection;
  }

  await openWeek(jess);
  for (const { event, name, color } of accounts) {
    const shown = jess.getByRole("button", { name: new RegExp(`^${event}, .*, ${name}$`) });
    await expect(shown).toBeVisible(READ);
    await expect(shown).toHaveAttribute("style", new RegExp(`--calendar: ${color}`));
  }
  await jess.getByRole("button", { name: /^Dentist/ }).click();
  await expect(jess.getByText("<b>Bring the card</b>")).toBeVisible();
  await expect(jess.getByRole("link", { name: "Open in Google" })).toHaveAttribute(
    "href",
    /^https:\/\/www\.google\.com\/calendar\/event\?eid=.+&authuser=robin%40home\.example$/,
  );
  if (project.name === "phone") await jess.getByRole("button", { name: "Close" }).click();
  await showDays(jess);

  // Its next read is at once after a test, and finds the calendar cut off
  await google.switch({ unreachable: ["robin@work.example"] });
  await write(jess, "POST", `${work}/test`);
  // Exactly: Replan, which is off meanwhile, says why with the same words
  const unread = jess.getByText("I can't read your Work calendar.", { exact: true });
  await expect(unread).toBeVisible(READ);
  await expect(jess.getByRole("button", { name: /^Standup, .*as last read at/ })).toBeVisible();
  await expect(jess.getByRole("button", { name: /^Kickoff, .*, Client$/ })).toBeVisible();

  await google.switch({ unreachable: [] });
  await jess.getByRole("button", { name: /^Reconnect/ }).click();
  await expect(unread).toBeHidden(READ);
});

// The Week (features §19b): three Google accounts in one week, in Google's colors, then a calendar that stops answering.

import { connect } from "./connect";
import { expect, test, write } from "./journey";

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
  // Today where the browser is, whatever the time it runs at
  const today = await jess.evaluate(() => new Date().toLocaleDateString("en-CA"));
  const time = (hour: number) => ({
    dateTime: `${today}T${String(hour).padStart(2, "0")}:00:00`,
    timeZone: "Europe/Brussels",
  });
  let work = "";
  for (const [n, { id, at, name, color, event }] of accounts.entries()) {
    await google.addAccount(id, [calendar(at, name, color)]);
    const content = { summary: event, description: "<b>Bring the card</b>" };
    const times = { start: time(9 + n), end: time(10 + n) };
    await google.putEvent("primary", `event${id}`, { ...content, ...times }, id);
    const connection = await connect(jess, id);
    if (name === "Work") work = connection;
  }

  await jess.getByRole("link", { name: "Week" }).click();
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

  // Its next read is at once after a test, and finds the calendar cut off
  await google.switch({ unreachable: ["robin@work.example"] });
  await write(jess, "POST", `${work}/test`);
  await expect(jess.getByText("I can't read your Work calendar.")).toBeVisible(READ);
  await expect(jess.getByRole("button", { name: /^Standup, .*as last read at/ })).toBeVisible();
  await expect(jess.getByRole("button", { name: /^Kickoff, .*, Client$/ })).toBeVisible();

  await google.switch({ unreachable: [] });
  await jess.getByRole("button", { name: /^Reconnect/ }).click();
  await expect(jess.getByText("I can't read your Work calendar.")).toBeHidden(READ);
});

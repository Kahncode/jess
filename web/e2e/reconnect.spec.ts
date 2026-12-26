// An account's life after it is connected (features §18b): its sign-in ends and is made again, or it leaves and comes
// back. Either way nothing of yours is lost, and Jess keeps to its one calendar.

import type { Page } from "@playwright/test";

import { connectAndTest } from "./connect";
import { ACCOUNT, type Google } from "./google";
import { expect, openWeek, read, test, write } from "./journey";

// The worker looks for accounts to read every 15 seconds, then reads the calendars
const READ = { timeout: 45_000 };

interface Connection {
  id: string;
  calendars: { name: string; jess: boolean }[];
}

/** The account's calendars called Jess: one made twice would be here twice. */
async function named(jess: Page) {
  const [connection] = await read<Connection[]>(jess, "/api/connections");
  return connection?.calendars.filter((calendar) => calendar.name === "Jess") ?? [];
}

const event = (jess: Page) => jess.getByRole("button", { name: /^Dentist/ });
const task = (jess: Page) => jess.getByRole("button", { name: "Done: Call the plumber" });
const openProjects = (jess: Page) => jess.getByRole("link", { name: "Projects" }).click();

/** Its test says whether it made the Jess calendar, or found the one there was. */
async function connected(jess: Page, how: "created" | "found") {
  const account = await connectAndTest(jess);
  await expect(jess.getByText(`I ${how} it, added an event and removed it`)).toBeVisible();
  return account;
}

/** An account connected, its Jess calendar made, with an event of today shown in the Week and a task in Projects. */
async function inUse(jess: Page, google: Google) {
  const hour = async (at: number) => ({
    dateTime: await jess.evaluate((h) => new Date(new Date().setHours(h, 0, 0, 0)).toJSON(), at),
  });
  const times = { start: await hour(11), end: await hour(12) };
  await google.putEvent("primary", "dentist1", { summary: "Dentist", ...times });
  const account = await connected(jess, "created");
  await openProjects(jess);
  await jess.getByRole("button", { name: "Add", exact: true }).first().click();
  await jess.getByRole("textbox", { name: "Name" }).fill("Call the plumber");
  await jess.getByRole("textbox", { name: "Name" }).press("Enter");
  await expect(task(jess)).toBeVisible();
  await openWeek(jess);
  await expect(event(jess)).toBeVisible(READ);
  return account;
}

test("a sign-in that ended is made again from the Inbox, and nothing is lost", async ({
  jess,
  google,
}, { project }) => {
  test.setTimeout(180_000);
  const { connection } = await inUse(jess, google);

  await google.endSignIn();
  // Two calls fail: one card
  await write(jess, "POST", `${connection}/test`);
  await write(jess, "POST", `${connection}/test`);
  await jess.goto("/inbox");
  const card = "I can't read your personal calendars";
  if (project.name === "phone") await jess.getByRole("button", { name: "All" }).click();
  await expect(jess.getByRole("button", { name: card })).toHaveCount(1, READ);
  await jess.getByRole("button", { name: card }).click();
  await jess.getByRole("button", { name: /^Reconnect/ }).click();
  await jess.locator(`button[value="${ACCOUNT}"]`).click();

  await expect(jess).toHaveURL(/\/settings\/connections\?reconnected=/);
  await expect(jess.getByRole("heading", { name: "It works again" })).toBeVisible(READ);
  await expect(jess.getByText("I found the Jess calendar")).toBeVisible();
  await jess.getByRole("button", { name: "Done" }).click();
  expect(await named(jess)).toHaveLength(1);

  await jess.goto("/inbox");
  const inbox = jess.getByText("Nothing needs you.").or(jess.locator(".inbox-item"));
  await expect(inbox).toBeVisible();
  await expect(jess.getByText(card)).toHaveCount(0);
  await openWeek(jess);
  await expect(event(jess)).toBeVisible(READ);
  await openProjects(jess);
  await expect(task(jess)).toBeVisible();
});

test("a removed account leaves nothing here, and finds its Jess calendar when it is back", async ({
  jess,
  google,
}) => {
  test.setTimeout(180_000);
  const { connection, calendar } = await inUse(jess, google);

  await jess.goto(`/settings/connections?open=${connection.split("/").at(-1) ?? ""}`);
  await jess.getByRole("button", { name: "Remove", exact: true }).click();
  await jess.getByRole("button", { name: "Remove it" }).click();
  await expect(jess.getByText("Removed Google, personal account")).toBeVisible(READ);
  expect(await read(jess, "/api/connections")).toEqual([]);
  const secrets = await read<{ connection: string }[]>(jess, "/api/secrets");
  expect(secrets.filter((secret) => secret.connection.startsWith("google:"))).toEqual([]);
  await openProjects(jess);
  await expect(task(jess)).toBeVisible();
  // The Week read again without it, not one still loading
  const week = jess.waitForResponse((answer) => answer.url().includes("/api/calendar/events"));
  await openWeek(jess);
  await week;
  await expect(event(jess)).toHaveCount(0);

  const again = await connected(jess, "found");
  expect(again.calendar).toBe(calendar);
  await write(jess, "POST", `${again.connection}/test`);
  expect(await named(jess)).toHaveLength(1);
  await openWeek(jess);
  await expect(event(jess)).toBeVisible(READ);
});

// A trip (features §7b, §19b): flights in Google, one card, and the week in its time. Google is the fake one.

import { connect } from "./connect";
import { lasting } from "./google";
import { answerCard, expect, read, test } from "./journey";
import { MAIN, nextWeek, openDay, PLANNED, weekOf } from "./planning";

const ACCOUNT = "2001";

test("flights raise one card, and your yes puts the week in the time there", async ({
  jess,
  google,
  models,
}, { project }) => {
  // The worker reads the calendar, then looks for trips in it
  test.setTimeout(150_000);
  const [monday = "", , wednesday = ""] = weekOf(1);
  await google.addAccount(ACCOUNT, [MAIN]);
  const put = (id: string, summary: string, starts: Date, ends: Date) =>
    google.putEvent(MAIN.id, id, { summary, ...lasting(starts, ends) }, ACCOUNT);
  await put("out", "Flight to Lisbon", nextWeek(0, "09:00"), nextWeek(0, "12:00"));
  await put("call", "Contoso call", nextWeek(1, "10:00"), nextWeek(1, "11:00"));
  await put("back", "Flight home", nextWeek(2, "16:00"), nextWeek(2, "19:00"));
  const found = {
    place: "Lisbon",
    time_zone: "Europe/Lisbon",
    first_day: monday,
    last_day: wednesday,
    events: [
      { number: 0, part: "goes" },
      { number: 1, part: "returns" },
    ],
  };
  // Before the key: it looks as soon as it has one and a calendar
  await models.next({ calls: "final_result", arguments: { trips: [found] } });
  await models.setUp(jess);
  await connect(jess, ACCOUNT);

  const asked = async () => {
    const groups = await read<Record<string, { id: string; kind: string }[]>>(
      jess,
      "/api/decisions",
    );
    return Object.values(groups)
      .flat()
      .find((each) => each.kind === "trips.found")?.id;
  };
  await expect.poll(asked, PLANNED).toBeTruthy();
  await jess.goto(`/inbox?open=${(await asked()) ?? ""}`);
  const question = /^You're in Lisbon .*: plan in its time\?$/;
  await expect(jess.getByRole("heading", { name: question })).toBeVisible();
  await expect(jess.getByText("It is 1 h behind home.")).toBeVisible();
  await expect(jess.getByRole("heading", { name: "In Lisbon time" })).toBeVisible();
  await answerCard(jess.getByRole("button", { name: /^Plan in Lisbon time/ }));

  await openDay(jess, 1);
  const trip = jess.getByRole("button", { name: /^Lisbon trip, in Lisbon time/ });
  await expect(trip).toBeVisible();
  const call = jess.getByRole("button", { name: /^Contoso call, .*09:00 to 10:00/ });
  await call.click();
  await expect(jess.getByText("10:00 to 11:00", { exact: true })).toBeVisible();
  if (project.name === "phone") await jess.getByRole("button", { name: "Close" }).click();

  await trip.click();
  await jess.getByRole("link", { name: "Open the trip" }).click();
  await expect(jess.getByRole("heading", { level: 1, name: "Lisbon trip" })).toBeVisible();
});

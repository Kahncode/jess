// Replanning (features §7, D84): what you moved in Google stays, the rest makes room, the travel follows, and one undo
// puts it back. With a calendar that can't be read, nothing is planned.

import type { Page } from "@playwright/test";

import { saveSecret } from "./connect";
import type { Google, Held } from "./google";
import { expect, test, write } from "./journey";
import {
  addTask,
  collisions,
  type Desk,
  MAIN,
  nextWeek,
  openDay,
  PLANNED,
  planningDesk,
  replan,
  timesOf,
} from "./planning";

const TASKS = [
  "Write the report",
  "Compare suppliers",
  "Prepare the training",
  "Read the contract",
];

async function plannedWeek(jess: Page, google: Google): Promise<Desk> {
  const desk = await planningDesk(jess, google);
  for (const title of TASKS) await addTask(jess, title, 60);
  return desk;
}

/** Home and a clinic some way off, which Google Maps knows. The key is the fake one's (maps_api.py). */
async function getAround(jess: Page, google: Google): Promise<string> {
  const clinic = { name: "Clinic Example", street: "Rue Basse 5" };
  await google.putPlace("clinic", { ...clinic, latitude: 50.87, longitude: 4.35 });
  await saveSecret(jess, "/api/places/maps-key/fields", "invented-maps-key-7be2");
  await write(jess, "PATCH", "/api/settings", { home_place: "12 Example Street, Exampleton" });
  return `${clinic.name}, ${clinic.street}`;
}

/** Whether Jess's trips there and back are right beside the appointment, and nowhere else. */
async function travelFits(desk: Desk, title: string): Promise<boolean> {
  const events = await desk.main();
  const visit = events.find((event) => event.title === title);
  const [there, back, ...others] = events.filter((event) => event.byJess);
  return (
    !others.length &&
    there?.ends.getTime() === visit?.starts.getTime() &&
    back?.starts.getTime() === visit?.ends.getTime()
  );
}

const find = (events: Held[], title: string): Held => {
  const found = events.find((event) => event.title === title);
  if (!found) throw new Error(`${title} isn't there`);
  return found;
};

test("a replan keeps what you moved in Google, makes room, and is undone", async ({
  jess,
  google,
}) => {
  test.setTimeout(150_000);
  const desk = await plannedWeek(jess, google);
  const location = await getAround(jess, google);
  await desk.meet("dentist1", "Dentist", 1, "14:00", "15:00", { location });
  await replan(jess);
  await expect.poll(() => travelFits(desk, "Dentist"), PLANNED).toBe(true);

  // The appointment comes on the first block, and you move the last one yourself
  const before = await desk.blocks();
  const [first, last] = [before[0], before.at(-1)];
  if (!first || !last) throw new Error("Nothing is planned");
  expect(before).toHaveLength(TASKS.length);
  // On a phone, what the plan did is in the day's place
  await openDay(jess, 0);
  const yours = [nextWeek(3, "11:00"), nextWeek(3, "12:00")] as const;
  await desk.move(find(await desk.main(), "Dentist"), first.starts, first.ends);
  await desk.move(last, ...yours);
  await jess.getByRole("button", { name: "Replan", exact: true }).click();

  await expect(jess.getByText(`You had moved ${last.title} to`)).toBeVisible(PLANNED);
  const after = await desk.blocks();
  expect(find(after, last.title)).toMatchObject({ starts: yours[0], ends: yours[1] });
  expect(find(after, first.title).starts).not.toEqual(first.starts);
  await expect.poll(() => travelFits(desk, "Dentist"), PLANNED).toBe(true);
  expect(collisions(after, await desk.main())).toEqual([]);

  await jess.getByRole("button", { name: "Undo the plan" }).click();
  await expect(jess.getByRole("heading", { name: "Plan undone" })).toBeVisible(PLANNED);
  // Your own move was no part of the plan
  const back = before.map((block) =>
    block.id === last.id ? { ...block, starts: yours[0], ends: yours[1] } : block,
  );
  expect(timesOf(await desk.blocks()).sort()).toEqual(timesOf(back).sort());
});

test("a replan refuses while a calendar can't be read, and says why", async ({ jess, google }) => {
  test.setTimeout(120_000);
  const desk = await plannedWeek(jess, google);
  await replan(jess);
  const before = await desk.blocks();
  expect(before).toHaveLength(TASKS.length);
  // On what is planned, so that a replan would have something to move
  const { starts, ends } = find(before, before[0]?.title ?? "");
  await desk.meet("visit1", "Visit", 4, "16:00", "17:00");
  await desk.move(find(await desk.main(), "Visit"), starts, ends);

  await google.switch({ unreachable: [MAIN.id] });
  await openDay(jess, 0);
  await jess.getByRole("button", { name: "Replan", exact: true }).click();
  const why = jess.getByText("I can't read your Home calendar, so I planned nothing.");
  await expect(why).toBeVisible(PLANNED);
  await expect(jess.getByRole("button", { name: "Replan", exact: true })).toBeDisabled();
  expect(timesOf(await desk.blocks())).toEqual(timesOf(before));
});

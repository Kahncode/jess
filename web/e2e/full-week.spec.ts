// A full week like user C's (docs/research), with invented data: two spaces with their hours, calls that can't be made
// at midday, lunch, meetings with a pause after them, and personal calls that only work in business hours.

import type { Page } from "@playwright/test";

import type { Held } from "./google";
import { expect, read, test, write } from "./journey";
import {
  addTask,
  clock,
  collisions,
  type Desk,
  idsOf,
  minutesOf,
  openDay,
  planningDesk,
  replan,
} from "./planning";

const WEEKDAYS = [0, 1, 2, 3, 4];
const LUNCH = ["13:00", "14:00"] as const;
const NO_CALLS = ["12:00", "14:30"] as const;
const PAUSE = 10;
const LONGEST_DAY = 360;

type Hours = "Work" | "Personal";
interface Planned {
  title: string;
  minutes: number;
  space: Hours;
  /** Its hours, when they aren't its space's. */
  hours?: Hours;
  call?: boolean;
  more?: object;
}
const TASKS: Planned[] = [
  { title: "Write the proposal", minutes: 240, space: "Work", more: { splittable: true } },
  { title: "Prepare the training", minutes: 90, space: "Work", more: { priority: "high" } },
  { title: "Compare suppliers", minutes: 60, space: "Work" },
  { title: "Clear the backlog", minutes: 120, space: "Work", more: { splittable: true } },
  { title: "Chase the printer", minutes: 15, space: "Work", call: true },
  { title: "Call the clinic", minutes: 15, space: "Personal", hours: "Work", call: true },
  { title: "Call the insurer", minutes: 30, space: "Personal", hours: "Work", call: true },
  { title: "Renew the permit", minutes: 45, space: "Personal", hours: "Work" },
  { title: "Plan the holiday", minutes: 60, space: "Personal" },
  { title: "Mend the bike", minutes: 60, space: "Personal" },
];

async function meetings(desk: Desk): Promise<void> {
  for (const day of [0, 2, 4])
    await desk.meet(`standup${String(day)}`, "Standup", day, "09:00", "10:00");
  // Two at once
  await desk.meet("workshop1", "Workshop", 1, "15:00", "16:30");
  await desk.meet("review1", "Review", 1, "16:00", "17:00");
  await desk.meet("catchup1", "Catch-up", 3, "09:30", "10:00");
  await desk.meet("board1", "Board", 3, "14:00", "16:00");
  await desk.meet("choir1", "Choir", 2, "19:30", "20:30");
}

async function rules(jess: Page): Promise<void> {
  const window = await idsOf(jess, "/api/windows");
  const space = await idsOf(jess, "/api/spaces");
  const add = (parameters: object, applies_to: object = {}) =>
    write(jess, "POST", "/api/rules", { parameters, applies_to, strength: "always" });
  for (const name of ["Work", "Personal"])
    await add({ kind: "hours", windows: [window(name)] }, { space_id: space(name) });
  await add({ kind: "no_go", starts: LUNCH[0], ends: LUNCH[1] });
  await add({ kind: "no_go", starts: NO_CALLS[0], ends: NO_CALLS[1] }, { mode: "call" });
  await add({ kind: "gap", minutes: PAUSE });
  // Already there, as a wish
  const all = await read<{ id: string; parameters: { kind: string } }[]>(jess, "/api/rules");
  const limit = all.find(({ parameters }) => parameters.kind === "limit_day");
  const parameters = { kind: "limit_day", minutes: LONGEST_DAY };
  await write(jess, "PATCH", `/api/rules/${limit?.id ?? ""}`, { parameters, strength: "always" });
}

async function tasks(jess: Page): Promise<void> {
  const window = await idsOf(jess, "/api/windows");
  for (const { title, minutes, space, hours, call, more } of TASKS) {
    const id = await addTask(jess, title, minutes, {
      space,
      ...(call && { mode: "call" }),
      ...more,
    });
    if (hours) {
      const said = { windows: [window(hours)], strength: "always" };
      await write(jess, "PUT", `/api/items/${id}/hours`, said);
    }
  }
}

/** The day of the week, 0 being Monday. */
const weekday = ({ starts }: Held) => (starts.getDay() + 6) % 7;
const within = ({ starts, ends }: Held, from: string, to: string) =>
  clock(starts) >= from && clock(ends) <= to;
const touches = ({ starts, ends }: Held, [from, to]: readonly [string, string]) =>
  clock(starts) < to && clock(ends) > from;

/** As the windows an instance starts with have them. */
function inHours(block: Held, hours: Hours): boolean {
  const works = WEEKDAYS.includes(weekday(block));
  if (hours === "Work") return works && within(block, "09:00", "18:00");
  return works ? within(block, "18:30", "21:30") : within(block, "10:00", "20:00");
}

/** What a block does that a rule forbids. */
function brokenBy(block: Held, events: Held[]): string[] {
  const task = TASKS.find(({ title }) => title === block.title);
  if (!task) return ["is no task"];
  const pause = events
    .map((event) => (block.starts.getTime() - event.ends.getTime()) / 60_000)
    .some((minutes) => minutes >= 0 && minutes < PAUSE);
  return [
    !inHours(block, task.hours ?? task.space) && "is outside its hours",
    touches(block, LUNCH) && "is at lunch",
    task.call && touches(block, NO_CALLS) && "calls at midday",
    pause && "leaves no pause after a meeting",
  ].filter((each) => typeof each === "string");
}

function broken(blocks: Held[], events: Held[]): string[] {
  const found = blocks.flatMap((block) =>
    brokenBy(block, events).map((what) => `${block.title}, ${block.starts.toString()}, ${what}`),
  );
  const long = [...WEEKDAYS, 5, 6].filter((day) => {
    const there = [...blocks, ...events].filter((each) => weekday(each) === day);
    return there.reduce((sum, each) => sum + minutesOf(each), 0) > LONGEST_DAY;
  });
  return [...found, ...long.map((day) => `Day ${String(day)} is too long`)];
}

test("a full week is planned with no collision, and every rule kept", async ({ jess, google }) => {
  test.setTimeout(120_000);
  const desk = await planningDesk(jess, google);
  await meetings(desk);
  await rules(jess);
  await tasks(jess);

  await replan(jess);
  await expect(jess.getByText(/didn't fit/)).toHaveCount(0);

  const [blocks, events] = [await desk.blocks(), await desk.main()];
  for (const { title, minutes } of TASKS) {
    const its = blocks.filter((block) => block.title === title);
    const planned = its.reduce((sum, block) => sum + minutesOf(block), 0);
    expect(planned, title).toBe(minutes);
  }
  expect(collisions(blocks, events)).toEqual([]);
  expect(broken(blocks, events)).toEqual([]);

  // The Week shows it as Google has it
  const [first] = blocks;
  if (!first) throw new Error("Nothing is planned");
  await openDay(jess, weekday(first));
  const name = new RegExp(
    `^${first.title}, .*, ${clock(first.starts)} to ${clock(first.ends)}, planned`,
  );
  await expect(jess.getByRole("button", { name })).toBeVisible();
});

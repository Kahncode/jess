// What the journeys about the plan start from: an account with its Jess calendar, hours that begin next Monday, and
// what the plan is checked against, which is what Google holds. All invented.

import type { Page } from "@playwright/test";

import { connectAndTest } from "./connect";
import { type Google, type Held, lasting } from "./google";
import { expect, read, write } from "./journey";

/** The account planned around, and its main calendar as Google lists it. */
const ACCOUNT = "2001";
export const MAIN = {
  id: "robin@home.example",
  summary: "robin@home.example",
  summaryOverride: "Home",
  accessRole: "owner",
  primary: true,
};
/** A replan reads the calendars, searches for a few seconds, then writes each block. */
export const PLANNED = { timeout: 45_000 };

const two = (value: number) => String(value).padStart(2, "0");
/** A day as the app's addresses have it: YYYY-MM-DD. */
export const dayOf = (at: Date) =>
  `${String(at.getFullYear())}-${two(at.getMonth() + 1)}-${two(at.getDate())}`;
/** The clock then: "09:30". */
export const clock = (at: Date) => `${two(at.getHours())}:${two(at.getMinutes())}`;
export const minutesOf = ({ starts, ends }: Pick<Held, "starts" | "ends">) =>
  (ends.getTime() - starts.getTime()) / 60_000;

/** The seven days of this week, or of one `weeks` later, from Monday. */
export function weekOf(weeks = 0): string[] {
  const now = new Date();
  const monday = now.getDate() - ((now.getDay() + 6) % 7) + 7 * weeks;
  return Array.from({ length: 7 }, (_, n) =>
    dayOf(new Date(now.getFullYear(), now.getMonth(), monday + n)),
  );
}

/** A moment of next week, the week the journeys plan: day 0 is Monday. */
export const nextWeek = (day: number, time: string) =>
  new Date(`${weekOf(1)[day] ?? ""}T${time}:00`);

interface Window {
  id: string;
  name: string;
  zone_mode: string;
  hours: { weekly: object[]; dates: object[] };
}

/**
 * Two weeks planned at once, with no hours left in this one: every plan is of the whole next week, the same whether the
 * journey runs on a Monday morning or a Sunday night.
 */
async function planNextWeek(jess: Page): Promise<void> {
  await write(jess, "PATCH", "/api/settings", { planning_weeks: 2 });
  const dates = weekOf().map((on) => ({ on, ranges: [] }));
  for (const { id, name, zone_mode, hours } of await read<Window[]>(jess, "/api/windows"))
    await write(jess, "PUT", `/api/windows/${id}`, { name, zone_mode, hours: { ...hours, dates } });
}

/** Hours all day today and tomorrow, once the plan is made: outside all windows is quiet, and little interrupts you then. */
export async function openAllDay(jess: Page): Promise<void> {
  const [first] = await read<Window[]>(jess, "/api/windows");
  if (!first) throw new Error("No windows");
  const { id, name, zone_mode, hours } = first;
  const now = new Date();
  const dates = [0, 1].map((more) => ({
    on: dayOf(new Date(now.getFullYear(), now.getMonth(), now.getDate() + more)),
    ranges: [{ starts: "00:00", ends: "00:00" }],
  }));
  await write(jess, "PUT", `/api/windows/${id}`, { name, zone_mode, hours: { ...hours, dates } });
}

const routineAt = (name: string) => `/api/automations/routines/${encodeURIComponent(name)}`;

/** Run a routine now. One that was never on is only tried, which turns it on. */
export const runNow = (jess: Page, name: string) =>
  write(jess, "POST", `${routineAt(name)}/run-now`);

/** Wait until a routine is on, with its next time. */
export async function untilOn(jess: Page, name: string): Promise<void> {
  const isOn = async () => {
    const all = await read<{ routine: string | null; next_at: string | null }[]>(
      jess,
      "/api/automations",
    );
    return all.some((each) => each.routine === name && each.next_at !== null);
  };
  await expect.poll(isOn, PLANNED).toBe(true);
}

/** What a routine Jess came with runs as. */
export async function routineOf(
  jess: Page,
  shipped: "brief" | "wrap" | "weekly_review",
): Promise<string> {
  const all = await read<{ shipped: string | null; runs_as: string }[]>(jess, "/api/routines");
  const found = all.find((each) => each.shipped === shipped);
  if (!found) throw new Error(`No ${shipped}`);
  return found.runs_as;
}

/**
 * The daily check of the plan, tried now, while there is nothing to check, then paused. The worker tries it once by itself
 * within seconds of the first plan: it would then move blocks while a journey changes Google.
 */
async function pauseDailyCheck(jess: Page): Promise<void> {
  await runNow(jess, "plan.check");
  await untilOn(jess, "plan.check");
  await write(jess, "POST", `${routineAt("plan.check")}/pause`);
}

export interface Desk {
  /** The Jess calendar, by its id at Google. */
  calendar: string;
  /** The blocks the plan has at Google. */
  blocks: () => Promise<Held[]>;
  /** What is in the main calendar, Jess's travel included. */
  main: () => Promise<Held[]>;
  /** An appointment of the main calendar, next week. */
  meet: (
    id: string,
    title: string,
    day: number,
    from: string,
    to: string,
    more?: object,
  ) => Promise<void>;
  move: (event: Held, starts: Date, ends: Date) => Promise<void>;
}

/** The account connected, with its Jess calendar, before anything is planned. */
export async function planningDesk(jess: Page, google: Google): Promise<Desk> {
  await google.addAccount(ACCOUNT, [MAIN]);
  const { calendar } = await connectAndTest(jess, ACCOUNT);
  await planNextWeek(jess);
  await pauseDailyCheck(jess);
  return {
    calendar,
    blocks: () => google.events(calendar, ACCOUNT),
    main: () => google.events(MAIN.id, ACCOUNT),
    meet: (id, title, day, from, to, more = {}) => {
      const times = lasting(nextWeek(day, from), nextWeek(day, to));
      return google.putEvent(MAIN.id, id, { summary: title, ...times, ...more }, ACCOUNT);
    },
    move: async ({ id }, starts, ends) => {
      const mine = (await google.events(calendar, ACCOUNT)).some((event) => event.id === id);
      await google.moveEvent(mine ? calendar : MAIN.id, id, starts, ends, ACCOUNT);
    },
  };
}

/** The ids of what has a name, such as the spaces and the windows. */
export async function idsOf(jess: Page, path: string): Promise<(name: string) => string> {
  const all = await read<{ id: string; name: string }[]>(jess, path);
  return (name) => {
    const found = all.find((each) => each.name === name);
    if (!found) throw new Error(`No ${name} in ${path}`);
    return found.id;
  };
}

/** A task, with its length in minutes. Returns its id. */
export async function addTask(
  jess: Page,
  title: string,
  minutes: number,
  { space = "Work", ...facets }: { space?: string } & Record<string, unknown> = {},
): Promise<string> {
  const space_id = (await idsOf(jess, "/api/spaces"))(space);
  const body = { title, estimate_min: minutes, space_id, ...facets };
  const added = await write<{ value: { id: string } }>(jess, "POST", "/api/items", body);
  return added.value.id;
}

/** The Week on a day of next week, the same address on a computer and a phone. */
export const openDay = (jess: Page, day: number) => jess.goto(`/week?day=${weekOf(1)[day] ?? ""}`);

/** Replan, as pressed on the Week, until it says what it did. */
export async function replan(jess: Page): Promise<void> {
  await openDay(jess, 0);
  await jess
    .getByRole("button", { name: "Plan my week" })
    .or(jess.getByRole("button", { name: "Replan", exact: true }))
    .click();
  await expect(jess.getByRole("heading", { name: "Your week is planned" })).toBeVisible(PLANNED);
}

/** The pairs that are at the same time, by their titles. */
export function collisions(blocks: Held[], events: Held[]): string[] {
  const overlap = (one: Held, other: Held) => one.starts < other.ends && other.starts < one.ends;
  return blocks.flatMap((block, at) =>
    [...blocks.slice(at + 1), ...events]
      .filter((other) => overlap(block, other))
      .map((other) => `${block.title}, ${clock(block.starts)}, is on ${other.title}`),
  );
}

/** Each with its times, to compare two plans. */
export const timesOf = (events: Held[]) =>
  events.map(({ title, starts, ends }) => `${title}: ${starts.toJSON()} to ${ends.toJSON()}`);

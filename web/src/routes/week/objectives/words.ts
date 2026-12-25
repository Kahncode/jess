// What the Objectives tab says of one: when it is planned, its due date, how long it takes, and how its groups are named.

import type { Formatter } from "@/lib/format";
import { dueDay, length } from "@/routes/projects/words";
import { addDays } from "../data";
import type { ShownWeek } from "../use-week";
import { weekName } from "../words";
import type { Objective, Suggestion } from "./data";

// A due date this near, in days, is marked while nothing is planned for it
const NEAR = 6;

type Planned = Objective["planned"][number];
type Item = Suggestion["item"];

/** A week in a sentence: "this week", "the week of 28/12/26". */
export function weekInWords(format: Formatter, first: string, weekOfToday: string): string {
  const name = weekName(format, first, weekOfToday);
  return `${name.startsWith("Week") ? "the " : ""}${name.charAt(0).toLowerCase()}${name.slice(1)}`;
}

/** A past week: its list is only read. */
export const isOver = ({ first, weekOfToday }: ShownWeek) => first < weekOfToday;
export const isComing = ({ first, weekOfToday }: ShownWeek) => first > weekOfToday;

/** "Today 14:30", or its day alone when the block has no time. */
export function plannedAt(format: Formatter, planned: Planned, now: Date): string {
  if (planned.starts_at) return format.when(planned.starts_at, now);
  return planned.on_date ? dueDay(format, planned.on_date, now) : "";
}

/** The day something was done, with the time when it was today. */
export function doneAt(format: Formatter, at: string, now: Date): string {
  const day = format.day(at, now);
  return day === "Today" ? format.when(at, now) : day;
}

/** What comes next of it, or the last that passed; the day it was done; or that nothing is planned. */
export function whenOf(format: Formatter, { state, item, planned }: Objective, now: Date): string {
  if (state === "done") return item.done_at ? doneAt(format, item.done_at, now) : "Done";
  const ahead = planned.find((each) =>
    each.ends_at
      ? Date.parse(each.ends_at) > now.getTime()
      : (each.on_date ?? "") >= format.dayKey(now),
  );
  const shown = ahead ?? planned.at(-1);
  return shown ? plannedAt(format, shown, now) : "Not planned yet";
}

/** A repeating one's current time, else its due date. */
export const dueOf = (item: Item): string | null => item.occurrence?.due_on ?? item.due;

/** Due within days, or late, with nothing planned for it. */
export function isPressing({ state, item }: Objective, today: string): boolean {
  const due = dueOf(item);
  return state === "not_planned" && due !== null && due <= addDays(today, NEAR);
}

/** "1 h 30"; of one with several tasks, what is done of the whole: "4 h of 8 h". */
export function takesOf(item: Item): string {
  const total = item.progress?.estimate_total_min;
  if (!total) return item.estimate_min ? length(item.estimate_min) : "";
  const done = item.progress?.estimate_done_min;
  return done ? `${length(done)} of ${length(total)}` : length(total);
}

/** "2 of 4 tasks", for one with tasks under it. */
export function tasksOf({ progress }: Item): string {
  if (!progress) return "";
  const { done, total } = progress;
  return `${String(done)} of ${String(total)} ${total === 1 ? "task" : "tasks"}`;
}

/** "2nd", "3rd", "21st". */
export function ordinal(n: number): string {
  const teen = n % 100 > 10 && n % 100 < 14;
  const end = teen ? "th" : ({ 1: "st", 2: "nd", 3: "rd" }[n % 10] ?? "th");
  return `${String(n)}${end}`;
}

/** "Contoso quote, due Tue 22/12", under a suggestion. */
export function suggestionNote(format: Formatter, { item, parent }: Suggestion): string {
  const due = dueOf(item);
  const when = due && dueDay(format, due);
  if (parent) return when ? `${parent.title}, due ${when}` : parent.title;
  return when ? `Due ${when}` : "";
}

export interface Group {
  title: string;
  rows: Objective[];
}

/**
 * Not planned yet, to do, done; a coming week has one list, as its plan isn't made. `kept`: the state of what was ticked
 * while the list shows, which stays in its place.
 */
export function groupsOf(
  objectives: readonly Objective[],
  shown: ShownWeek,
  called: string,
  kept: ReadonlyMap<string, Objective["state"]>,
): Group[] {
  const of = (...states: Objective["state"][]) =>
    objectives.filter((each) => states.includes(kept.get(each.item.id) ?? each.state));
  const open = isComing(shown)
    ? [{ title: `For ${called}`, rows: of("not_planned", "to_do") }]
    : [
        { title: "Not planned yet", rows: of("not_planned") },
        { title: "To do", rows: of("to_do") },
      ];
  return [...open, { title: "Done", rows: of("done") }].filter((group) => group.rows.length);
}

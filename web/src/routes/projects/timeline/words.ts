// What the timeline says of an item in words: when it is, how much room it has, and what it comes after (voice.md).

import type { Formatter } from "@/lib/format";
import { dueDay, plural } from "../words";
import type { TimedItem } from "./data";

const DAY_MS = 24 * 60 * 60 * 1000;

/** "Today" reads "today" inside a sentence; a weekday keeps its capital. */
const inside = (day: string) =>
  day.replace(/^(Today|Tomorrow|Yesterday)/, (word) => word.toLowerCase());

/** Days from one day to another, each YYYY-MM-DD. */
export const daysBetween = (from: string, to: string) =>
  Math.round((Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / DAY_MS);

/** "Tomorrow 09:00 to 10:30", "Today to Thursday", "Waiting on Marta until Friday", "Done today". */
export function whenWords(format: Formatter, item: TimedItem, now: Date): string {
  const { starts_at: starts, ends_at: ends } = item;
  if (!starts || !ends) return "No time yet";
  if (item.status === "done") return `Done ${inside(format.day(ends, now))}`;
  // A moment before its end: a day's is the midnight after it
  const last = new Date(Date.parse(ends) - 1);
  if (item.waiting_on)
    return `Waiting on ${item.waiting_on} until ${inside(format.day(last, now))}`;
  if (item.on_date) return dueDay(format, item.on_date, now);
  const day = format.day(starts, now);
  return format.dayKey(starts) === format.dayKey(last)
    ? `${day} ${format.time(starts)} to ${format.time(ends)}`
    : `${day} to ${inside(format.day(last, now))}`;
}

export const dueWords = (format: Formatter, item: Pick<TimedItem, "due">, now: Date) =>
  item.due && `Due ${inside(dueDay(format, item.due, now))}`;

/** What it waits for, which isn't done: 'After "Outline" and "Slides"'. */
export function afterWords(item: Pick<TimedItem, "after">): string | null {
  const names = item.after.filter((each) => !each.done).map((each) => `"${each.title}"`);
  const last = names.pop();
  if (!last) return null;
  return `After ${names.length ? `${names.join(", ")} and ` : ""}${last}`;
}

export interface Room {
  /** "3 days of room", "Less than a day of room", "No room", "2 days late". */
  words: string;
  /** A day at most. */
  tight: boolean;
  /** What says so: 'before "Send it" is due, Tue 22/12'. */
  why: string;
}

/** Whole days from one moment to a later one, by the clock: 24 hours, or 23 when the clocks change. */
function wholeDays(format: Formatter, from: string, to: string): number {
  const days = daysBetween(format.dayKey(from), format.dayKey(to));
  return format.clock(to) < format.clock(from) ? days - 1 : days;
}

/** How far it can slip. Null: it is done, has no time, or nothing says when it has to end. */
export function roomOf(format: Formatter, item: TimedItem, now: Date): Room | null {
  const { latest, ends_at: ends } = item;
  if (!latest || !ends) return null;
  const why = (late: boolean) => {
    const itself = latest.id === item.id;
    const word = late ? "for" : "before";
    if (latest.due) {
      const day = inside(dueDay(format, latest.due, now));
      if (itself) return late ? `, due ${day}` : ` before it is due, ${day}`;
      return late
        ? ` for "${latest.title}", due ${day}`
        : ` before "${latest.title}" is due, ${day}`;
    }
    return ` ${word} "${latest.title}"`;
  };
  const left = Date.parse(latest.ends_at) - Date.parse(ends);
  if (left < 0) {
    const days = wholeDays(format, latest.ends_at, ends);
    const words = days ? `${plural(days, "day")} late` : "Less than a day late";
    return { words, tight: true, why: why(true) };
  }
  const days = wholeDays(format, ends, latest.ends_at);
  const some = days ? `${plural(days, "day")} of room` : "Less than a day of room";
  return { words: left ? some : "No room", tight: days <= 1, why: why(false) };
}

/** All of it, for a screen reader. */
export function saidOf(format: Formatter, item: TimedItem, now: Date): string {
  const parts = [
    whenWords(format, item, now),
    afterWords(item),
    dueWords(format, item, now),
    roomOf(format, item, now)?.words,
  ];
  return parts.filter(Boolean).join(". ");
}

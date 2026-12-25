// The day in order (daily-1-today.js): whole days first, then what is planned, your events and the travel by when each
// starts, and what has no time yet last. By the clock of where you are.

import type { Formatter } from "@/lib/format";
import { spokenWhen } from "@/routes/inbox/time-words";
import { length } from "@/routes/projects/words";
import { daysOf, type Entry, entriesOf, timesOf } from "@/routes/week/arrange";
import { nameOf } from "@/routes/week/words";
import type { DayTask, DayView, Trip } from "./data";

export interface TaskRow {
  kind: "task";
  id: string;
  task: DayTask;
  time: string;
  note: string | undefined;
  length: string | undefined;
}
export interface EventRow {
  kind: "event";
  id: string;
  time: string;
  name: string;
  note: string | undefined;
  length: string | undefined;
  /** Its times; null on whole days. */
  starts: string | null;
  ends: string | null;
}
export interface TripRow {
  kind: "trip";
  id: string;
  time: string;
  text: string;
}
export type Row = TaskRow | EventRow | TripRow;

const DAY_MINUTES = 24 * 60;
const minutes = (from: string, to: string) =>
  Math.floor((Date.parse(to) - Date.parse(from)) / 60_000);

/** How long it lasts: nothing for one of a day and more. */
function lasts(from: string, to: string): string | undefined {
  const total = minutes(from, to);
  return total > 0 && total < DAY_MINUTES ? length(total) : undefined;
}

/** For what began before the day, or goes on after it: "Since yesterday 22:00", "Until tomorrow 02:00". */
function beyond(starts: string, ends: string, day: string, format: Formatter) {
  const said = [
    format.dayKey(starts) < day && `Since ${spokenWhen(format, starts)}`,
    // One that ends at midnight isn't on the next day
    format.dayKey(new Date(Date.parse(ends) - 1)) > day && `Until ${spokenWhen(format, ends)}`,
  ].filter(Boolean);
  return said.length ? said.join(". ") : undefined;
}

function taskRow(task: DayTask, day: string, format: Formatter): TaskRow {
  const { starts_at: starts, ends_at: ends } = task;
  const row = { kind: "task", id: task.id, task } as const;
  if (!starts || !ends) {
    const note = task.done ? (task.project ?? undefined) : "Not planned yet";
    return { ...row, time: "Later", note, length: undefined };
  }
  return {
    ...row,
    time: format.time(starts),
    note: beyond(starts, ends, day, format) ?? task.project ?? undefined,
    length: lasts(starts, ends),
  };
}

function eventRow(entry: Extract<Entry, { kind: "google" }>, day: string, format: Formatter) {
  const { event, calendar } = entry;
  const times = timesOf(entry);
  const where = event.place || calendar?.name;
  const row: EventRow = {
    kind: "event",
    id: event.id,
    name: nameOf(entry),
    time: times ? format.time(times.starts) : "All day",
    note: (times && beyond(times.starts, times.ends, day, format)) ?? where,
    length: times ? lasts(times.starts, times.ends) : undefined,
    starts: times?.starts ?? null,
    ends: times?.ends ?? null,
  };
  return row;
}

const GOING: Record<NonNullable<Trip["mode"]>, string> = {
  bike: "Bike",
  transit: "Public transport",
  driving: "Drive",
  walking: "Walk",
  taxi: "Taxi",
};

/** "Bike to Lunch with Tom, 15 min", "Bike back, 15 min". */
function tripText(trip: Trip, starts: string, ends: string, names: ReadonlyMap<string, string>) {
  const name = names.get(trip.event_id ?? trip.block_id ?? "") ?? trip.destination;
  const where = trip.way === "back" ? " back" : name ? ` to ${name}` : "";
  const late = trip.in_time ? "" : ". You can't be there in time";
  return `${trip.mode ? GOING[trip.mode] : "Travel"}${where}, ${length(minutes(starts, ends))}${late}`;
}

/** The events of the day itself: the answer has those that touch it where Jess read it. */
export function eventsOf(view: DayView, format: Formatter): EventRow[] {
  return entriesOf({ events: view.events, blocks: [], calendars: view.calendars }).flatMap(
    (entry) => {
      const { first, last } = daysOf(entry, format);
      const on = entry.kind === "google" && first <= view.day && view.day <= last;
      return on ? [eventRow(entry, view.day, format)] : [];
    },
  );
}

export function arrangeDay(view: DayView, format: Formatter): Row[] {
  const events = eventsOf(view, format);
  const names = new Map([
    ...view.tasks.map((task) => [task.id, task.title] as const),
    ...events.map((event) => [event.id, event.name] as const),
  ]);
  const placed: { at: number; row: Row }[] = [
    ...events.map((row) => ({ at: row.starts ? Date.parse(row.starts) : -Infinity, row })),
    // A trip with no known time isn't drawn: there is no time to go at
    ...view.trips.flatMap((trip) => {
      const { starts_at: starts, ends_at: ends } = trip;
      if (!starts || !ends) return [];
      const text = tripText(trip, starts, ends, names);
      const row: Row = { kind: "trip", id: trip.id, time: format.time(starts), text };
      return [{ at: Date.parse(starts), row }];
    }),
    ...view.tasks.map((task) => ({
      at: task.starts_at ? Date.parse(task.starts_at) : Infinity,
      row: taskRow(task, view.day, format),
    })),
  ];
  // Two at the same time keep their order; Infinity - Infinity is NaN, so compared, not subtracted
  return placed.sort((a, b) => (a.at < b.at ? -1 : a.at > b.at ? 1 : 0)).map(({ row }) => row);
}

/** What is left free in your windows from now, in minutes; null when that isn't known. */
export function spareOf(view: DayView, now: Date): number | null {
  if (!view.free) return null;
  const from = now.getTime();
  const left = view.free.reduce(
    (sum, { starts_at, ends_at }) =>
      sum + Math.max(0, Date.parse(ends_at) - Math.max(from, Date.parse(starts_at))),
    0,
  );
  return Math.floor(left / 60_000);
}

/** "First thing tomorrow: Slides, at 09:00.", never what began before tomorrow and runs past midnight. */
export function firstOf(tomorrow: DayView, format: Formatter): string | undefined {
  for (const row of arrangeDay(tomorrow, format)) {
    const starts = row.kind === "event" ? row.starts : row.kind === "task" && row.task.starts_at;
    if (!starts || row.kind === "trip" || format.dayKey(starts) < tomorrow.day) continue;
    const name = row.kind === "event" ? row.name : row.task.title;
    return `First thing tomorrow: ${name}, at ${row.time}.`;
  }
  return undefined;
}

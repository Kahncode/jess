// A window's hours as the editor changes them: one range of one day at a time, the others staying.

import { minutesOf, type Range, timeText, withRange } from "@/lib/hours";
import type { Window } from "./data";

/** A range of a window: the nth of a day, 0 being Monday. It stays the nth however it is moved. */
export interface Spot {
  window: string;
  day: number;
  nth: number;
}

export const spotId = ({ window, day, nth }: Spot) => `${window} ${String(day)} ${String(nth)}`;

export function spotOf(id: string): Spot {
  const [window = "", day, nth] = id.split(" ");
  return { window, day: Number(day), nth: Number(nth) };
}

interface Hours {
  starts: string;
  ends: string;
}

export const rangeOf = ({ starts, ends }: Hours): Range => ({
  from: minutesOf(starts),
  to: minutesOf(ends, true),
});
export const hoursOf = (range: Range): Hours => ({
  starts: timeText(range.from),
  ends: timeText(range.to),
});

/** Its ranges on a day of the week, the first one first. */
export function rangesOn(window: Window, day: number): Range[] {
  return window.hours.weekly
    .filter((each) => each.day === day)
    .map(rangeOf)
    .sort((a, b) => a.from - b.from);
}

/** The window with these ranges that day. */
export function withDay(window: Window, day: number, ranges: readonly Range[]): Window {
  const weekly = [
    ...window.hours.weekly.filter((each) => each.day !== day),
    ...ranges.map((range) => ({ day, ...hoursOf(range) })),
  ].sort((a, b) => a.day - b.day || a.starts.localeCompare(b.starts));
  return { ...window, hours: { ...window.hours, weekly } };
}

export function withSpot(window: Window, { day, nth }: Spot, range: Range): Window {
  const ranges = rangesOn(window, day).map((each, at) => (at === nth ? range : each));
  return withDay(window, day, ranges);
}

export function withoutSpot(window: Window, { day, nth }: Spot): Window {
  return withDay(
    window,
    day,
    rangesOn(window, day).filter((_, at) => at !== nth),
  );
}

const equal = (a: Range, b: Range) => a.from === b.from && a.to === b.to;

/** The days it has this very range. */
export function daysWith(window: Window, range: Range): number[] {
  return [0, 1, 2, 3, 4, 5, 6].filter((day) =>
    rangesOn(window, day).some((each) => equal(each, range)),
  );
}

/** With this range that day too, in place of those it meets; or without it, when it was there. */
export function toggled(window: Window, day: number, range: Range): Window {
  const ranges = rangesOn(window, day);
  const there = ranges.some((each) => equal(each, range));
  return withDay(
    window,
    day,
    there ? ranges.filter((each) => !equal(each, range)) : withRange(ranges, range),
  );
}

/** With an exception on a date, `null` being nothing that day; or without any, with `undefined`. */
export function withDate(window: Window, on: string, range: Range | null | undefined): Window {
  const others = window.hours.dates.filter((each) => each.on !== on);
  const added = range === undefined ? [] : [{ on, ranges: range ? [hoursOf(range)] : [] }];
  const dates = [...others, ...added].sort((a, b) => a.on.localeCompare(b.on));
  return { ...window, hours: { ...window.hours, dates } };
}

// Where each event and block goes on the days shown: at its times in a day's column, beside those at the same time, or
// across the top when it takes whole days or a day and more. By the clock of the user's time zone, so a day whose clocks
// change is drawn as any other. On a trip, by the clock of where you will be.

import type { Formatter } from "@/lib/format";
import type { Away } from "@/routes/trips/data";
import type { Block, Calendar, CalendarEvent, Trip } from "./data";

/** Where a block was until something came there. */
export interface Ghost {
  block: string;
  title: string;
  /** Until what came on it: what is left of its place. */
  starts_at: string;
  ends_at: string;
  /** Where Jess moved it. */
  now: string;
  /** What came. */
  by: string[];
}

/** Time off: an event of yours, or a public holiday, whatever the spaces it is for. */
export interface TimeOff {
  why: "time_off" | "holiday";
  title: string;
  /** The event it is drawn in place of. */
  event: string | null;
  spaces: string[];
  space_ids: string[];
  starts_at: string;
  ends_at: string;
}

export type Entry =
  | { kind: "google"; id: string; event: CalendarEvent; calendar: Calendar | undefined }
  | { kind: "jess"; id: string; block: Block }
  | { kind: "travel"; id: string; trip: Trip }
  | { kind: "ghost"; id: string; ghost: Ghost }
  | { kind: "away"; id: string; away: Away }
  | { kind: "off"; id: string; off: TimeOff };

export interface Timed {
  entry: Entry;
  /** Hours by the clock: 9.5 is 09:30. */
  from: number;
  to: number;
  /** Its place among those at the same time, from 0, and how many places there are. */
  lane: number;
  lanes: number;
}

export interface Across {
  entry: Entry;
  /** The first of the days shown it is on, from 0, and how many of them. */
  first: number;
  days: number;
  row: number;
}

export interface Arranged {
  across: Across[];
  /** For each day shown, by when they start. */
  columns: Timed[][];
  /** The hours drawn: 08:00 to 20:00, and more when something is outside them. */
  start: number;
  end: number;
}

const HOUR_MS = 60 * 60 * 1000;
const DAY_HOURS = 24;
/** The least an entry is drawn as, in hours: a line of text. */
export const SHORTEST = 0.45;
const USUAL = { start: 8, end: 20 };
const NEVER = "9999-12-30T00:00:00Z";

interface Shown {
  events: CalendarEvent[];
  blocks: Block[];
  calendars: Calendar[];
}

/** What is on the days, from the API's answer: an invitation you declined isn't. */
export function entriesOf(period: Shown): Entry[] {
  const calendars = new Map(period.calendars.map((calendar) => [calendar.id, calendar]));
  const events = period.events
    .filter((event) => event.reply !== "declined")
    .map((event): Entry => {
      const calendar = calendars.get(event.calendar_id);
      return { kind: "google", id: event.id, event, calendar };
    });
  return [
    ...events,
    ...period.blocks.map((block): Entry => ({ kind: "jess", id: block.id, block })),
  ];
}

export interface Times {
  starts: string;
  ends: string;
}

function heldBy(entry: Entry): { starts_at: string | null; ends_at: string | null } {
  if (entry.kind === "google") return entry.event;
  if (entry.kind === "jess") return entry.block;
  if (entry.kind === "travel") return entry.trip;
  if (entry.kind === "off") return entry.off;
  // Until you are back
  if (entry.kind === "away") return { ...entry.away, ends_at: entry.away.ends_at ?? NEVER };
  return entry.ghost;
}

/** Its times, or null when it is on whole days. */
export function timesOf(entry: Entry): Times | null {
  const it = heldBy(entry);
  const whole =
    (entry.kind === "google" && entry.event.starts_on !== null) ||
    (entry.kind === "jess" && entry.block.on_date !== null);
  return whole || !it.starts_at || !it.ends_at ? null : { starts: it.starts_at, ends: it.ends_at };
}

/** The last day it is on: one that ends at midnight isn't on the next. */
function lastDay({ starts, ends }: Times, format: Formatter): string {
  const before = Math.max(Date.parse(starts), Date.parse(ends) - 1);
  const last = format.dayKey(new Date(before));
  const first = format.dayKey(starts);
  // Flying west over midnight, you may land the day before
  return last < first ? first : last;
}

/** The first and last day it is on, both YYYY-MM-DD. */
export function daysOf(entry: Entry, format: Formatter): { first: string; last: string } {
  const times = timesOf(entry);
  if (times) return { first: format.dayKey(times.starts), last: lastDay(times, format) };
  if (entry.kind !== "google") {
    const day = entry.kind === "jess" ? (entry.block.on_date ?? "") : "";
    return { first: day, last: day };
  }
  const { starts_on, ends_on } = entry.event;
  // `ends_on` is the day after the last
  const last = new Date(Date.parse(`${ends_on ?? ""}T00:00:00Z`) - 1).toISOString().slice(0, 10);
  return { first: starts_on ?? "", last };
}

/** Whether it is on one of the days, at least in part. */
export function isOn(entry: Entry, days: string[], format: Formatter): boolean {
  const { first, last } = daysOf(entry, format);
  return days.some((day) => first <= day && day <= last);
}

const lasts = ({ starts, ends }: Times) => (Date.parse(ends) - Date.parse(starts)) / HOUR_MS;

/** What of it is on a day, in hours by the clock. */
export function clockOn(
  times: Times,
  day: string,
  format: Formatter,
): { from: number; to: number } {
  const from = format.dayKey(times.starts) === day ? format.clock(times.starts) : 0;
  const ends = format.dayKey(times.ends);
  let to = ends === day ? format.clock(times.ends) : ends < day ? 0 : DAY_HOURS;
  // The clocks went back while it lasted: it is drawn as long as it is
  if (to < from) to = Math.min(DAY_HOURS, from + lasts(times));
  return { from, to };
}

/** Those at the same time side by side: each in the first place that is free, and all of a group as wide. */
export function sideBySide(timed: Timed[]): Timed[] {
  const sorted = [...timed].sort((a, b) => a.from - b.from || b.to - a.to);
  const placed: Timed[] = [];
  let group: Timed[] = [];
  let ends: number[] = [];
  const close = () => {
    placed.push(...group.map((each) => ({ ...each, lanes: ends.length })));
    group = [];
    ends = [];
  };
  for (const each of sorted) {
    // As they are drawn: two short ones in a row would cover each other
    const from = Math.min(each.from, DAY_HOURS - SHORTEST);
    // A trip ends where what it is for begins: it stays above it, however short
    const least = each.entry.kind === "travel" ? 0 : SHORTEST;
    if (ends.every((end) => end <= from)) close();
    const free = ends.findIndex((end) => end <= from);
    const lane = free === -1 ? ends.length : free;
    ends[lane] = Math.max(each.to, from + least);
    group.push({ ...each, from, lane });
  }
  close();
  return placed;
}

/**
 * A day on which you go to another time zone: what comes before, then what comes after. Going west, the same hours may
 * come again: both are then at their own times, the later ones beside the others rather than over them.
 */
function overTurns(timed: Timed[], format: Formatter): Timed[] {
  const parts = new Map<number, Timed[]>();
  for (const each of timed) {
    const starts = Date.parse(timesOf(each.entry)?.starts ?? "");
    const turned = format.turns.filter(({ at }) => at <= starts).length;
    parts.set(turned, [...(parts.get(turned) ?? []), each]);
  }
  const inOrder = [...parts].sort(([one], [other]) => one - other).map(([, part]) => part);
  const again = inOrder.some((part, n) => {
    const next = inOrder[n + 1] ?? [];
    return Math.min(...next.map(({ from }) => from)) < Math.max(...part.map(({ to }) => to));
  });
  if (!again) return sideBySide(timed);
  return inOrder.flatMap((part, n) =>
    sideBySide(part).map((each) => ({
      ...each,
      lane: each.lane + n * each.lanes,
      lanes: each.lanes * inOrder.length,
    })),
  );
}

/** Each in the first row where its days are free. */
function inRows(across: Omit<Across, "row">[]): Across[] {
  const rows: number[] = [];
  return [...across]
    .sort((a, b) => a.first - b.first || b.days - a.days)
    .map((each) => {
      const free = rows.findIndex((next) => next <= each.first);
      const row = free === -1 ? rows.length : free;
      rows[row] = each.first + each.days;
      return { ...each, row };
    });
}

export function arrange(entries: Entry[], days: string[], format: Formatter): Arranged {
  const across: Omit<Across, "row">[] = [];
  const columns = days.map((): Timed[] => []);
  for (const entry of entries) {
    const { first, last } = daysOf(entry, format);
    const shown = days.flatMap((day, n) => (first <= day && day <= last ? [n] : []));
    const [start] = shown;
    if (start === undefined) continue;
    const times = timesOf(entry);
    const band = entry.kind === "away" || entry.kind === "off";
    if (!times || band || lasts(times) >= DAY_HOURS)
      across.push({ entry, first: start, days: shown.length });
    else {
      for (const n of shown) {
        const at = clockOn(times, days[n] ?? "", format);
        columns[n]?.push({ entry, ...at, lane: 0, lanes: 1 });
      }
    }
  }
  const placed = columns.map((timed) => overTurns(timed, format));
  const all = placed.flat();
  return {
    across: inRows(across),
    columns: placed,
    start: Math.min(USUAL.start, ...all.map((each) => Math.floor(each.from))),
    end: Math.max(
      USUAL.end,
      ...all.map((each) => Math.ceil(Math.max(each.to, each.from + SHORTEST))),
    ),
  };
}

export interface Clash {
  block: Block;
  events: CalendarEvent[];
}

/** The blocks still to come that are at the same time as something that keeps you busy. */
export function clashesOf(entries: Entry[], now: Date): Clash[] {
  const busy = entries.flatMap((entry) =>
    entry.kind === "google" && entry.event.busy ? [entry.event] : [],
  );
  return entries.flatMap((entry) => {
    const times = entry.kind === "jess" && !entry.block.done ? timesOf(entry) : null;
    if (entry.kind !== "jess" || !times || Date.parse(times.ends) <= now.getTime()) return [];
    const events = busy.filter(
      (event) =>
        Date.parse(event.starts_at) < Date.parse(times.ends) &&
        Date.parse(event.ends_at) > Date.parse(times.starts),
    );
    return events.length ? [{ block: entry.block, events }] : [];
  });
}

/** What opens by itself on a computer: what is on now or comes next, else the first shown. */
export function firstToOpen(entries: Entry[], days: string[], format: Formatter, now: Date) {
  const at = (entry: Entry) => timesOf(entry)?.starts ?? daysOf(entry, format).first;
  const shown = entries
    .filter((entry) => isOn(entry, days, format))
    .sort((a, b) => Date.parse(at(a)) - Date.parse(at(b)));
  // Not a trip, nor where a block was
  const timed = shown.filter(
    (entry) => timesOf(entry) && (entry.kind === "google" || entry.kind === "jess"),
  );
  return (
    timed.find((entry) => Date.parse(timesOf(entry)?.ends ?? "") > now.getTime()) ??
    timed[0] ??
    shown[0]
  );
}

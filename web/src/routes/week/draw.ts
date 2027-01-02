// What the calendar component is given: the entries arranged on the days shown, with their words.

import type { AcrossEntry, Band, TimedEntry, WeekEntry, WeekProps } from "@/components/week";
import type { Formatter } from "@/lib/format";
import { listed } from "@/routes/projects/when/words";
import {
  arrange,
  type Clash,
  clockOn,
  daysOf,
  type Entry,
  isOn,
  type TimeOff,
  timesOf,
} from "./arrange";
import type { PlanDay } from "./data";
import { type LongDay, overtimeOf } from "./plan/over";
import { dayName, hoursOf, nameOf, readAt, spareOf, whenOf } from "./words";

export interface Shown {
  entries: Entry[];
  /** The days drawn: seven, or one on a phone. */
  days: string[];
  clashes: Clash[];
  /** A calendar can't be read: what is planned from today on is unsure. */
  unsure: boolean;
  /** Your windows and the time left, of the days known. */
  plan: PlanDay[];
  /** The days over your limit. */
  over: LongDay[];
  /** By the clock your windows were read for, when they will follow you to another. */
  windowsBy?: Formatter | undefined;
  /** What the filter doesn't find. */
  faded: ReadonlySet<string>;
}

/** What its look says, in words. */
function said(entry: Entry, clash: boolean, format: Formatter, now: Date): string[] {
  if (entry.kind === "jess")
    return [
      "planned",
      entry.block.done && "done",
      entry.block.pinned && "you put it there",
      clash && "at the same time as an event",
    ].filter((word) => typeof word === "string");
  if (entry.kind === "travel") return ["travel"];
  if (entry.kind === "ghost") return ["moved since"];
  if (entry.kind === "away") return ["trip"];
  if (entry.kind === "off") return [`off ${listed(entry.off.spaces)}`];
  const { calendar } = entry;
  const read = calendar?.last_read_at;
  return [
    calendar?.name ?? "",
    calendar?.problem && read ? `as last read at ${readAt(format, read, now)}` : "",
  ].filter(Boolean);
}

/** What its look depends on, besides its kind. */
function lookOf(entry: Entry, clash: boolean, format: Formatter): Partial<WeekEntry> {
  if (entry.kind === "jess") {
    const { done, pinned } = entry.block;
    const { first, last } = daysOf(entry, format);
    return { done, clash, pinned, movable: !done && timesOf(entry) !== null && first === last };
  }
  if (entry.kind !== "google") return {};
  const { calendar } = entry;
  return { calendar: calendar?.color ?? undefined, stale: Boolean(calendar?.problem) };
}

function drawn(entry: Entry, shown: Shown, format: Formatter, now: Date): WeekEntry {
  const clash = shown.clashes.some(({ block }) => block.id === entry.id);
  const words = [nameOf(entry), whenOf(entry, format), ...said(entry, clash, format, now)];
  if (shown.faded.has(entry.id)) words.push("not in this view");
  return {
    id: entry.id,
    kind: entry.kind,
    name: nameOf(entry),
    time: hoursOf(entry, format),
    label: words.join(", "),
    faded: shown.faded.has(entry.id),
    ...lookOf(entry, clash, format),
  };
}

// A day whose clocks go forward has 23 hours
const WHOLE_DAY_MS = 23 * 60 * 60 * 1000;

/** Of a day or more, each once whatever the spaces it is for, and the Google events it stands for. */
export function timesOff(days: readonly PlanDay[]): Extract<Entry, { kind: "off" }>[] {
  const found = new Map<string, TimeOff>();
  for (const each of days.flatMap((day) => day.off)) {
    const { why, title, starts_at, ends_at, space, space_id, event_ids: events } = each;
    if (Date.parse(ends_at) - Date.parse(starts_at) < WHOLE_DAY_MS) continue;
    // The times first: an address takes so much of it, and a title may be long
    const id = `off:${starts_at} ${ends_at} ${why} ${title}`.slice(0, 100);
    const known = found.get(id);
    if (!known) {
      const of = { spaces: [space], space_ids: [space_id] };
      found.set(id, { why, title, events: [...events], starts_at, ends_at, ...of });
      continue;
    }
    known.events.push(...events);
    if (known.space_ids.includes(space_id)) continue;
    known.spaces.push(space);
    known.space_ids.push(space_id);
  }
  return [...found].map(([id, off]) => ({ kind: "off", id, off }));
}

/** The trip a day is on. */
const awayOn = (day: string, { entries }: Pick<Shown, "entries">, format: Formatter) =>
  entries.find((entry) => entry.kind === "away" && isOn(entry, [day], format));

/** When nothing of a space that is off is planned. */
const offBands = (day: string, { entries }: Shown, format: Formatter): Band[] =>
  entries.flatMap((entry) => {
    const times = entry.kind === "off" && isOn(entry, [day], format) && timesOf(entry);
    return times
      ? [{ id: entry.id, name: nameOf(entry), off: true, ...clockOn(times, day, format) }]
      : [];
  });

/** Its windows, by the clock. */
const bandsOf = (day: string, plan: PlanDay | undefined, format: Formatter): Band[] =>
  (plan?.windows ?? []).map(({ window_id: id, name, starts_at, ends_at }) => ({
    id: `${id} ${starts_at}`,
    name,
    ...clockOn({ starts: starts_at, ends: ends_at }, day, format),
  }));

/** What the phone's strip says of a day: on a trip, or off. */
export function markOf(day: string, shown: Pick<Shown, "entries">, format: Formatter) {
  if (awayOn(day, shown, format)) return "trip" as const;
  const off = shown.entries.some((entry) => entry.kind === "off" && isOn(entry, [day], format));
  return off ? ("off" as const) : undefined;
}

const isWeekend = (day: string) => [0, 6].includes(new Date(`${day}T00:00:00Z`).getUTCDay());

export function weekProps(
  shown: Shown,
  format: Formatter,
  now: Date,
): Omit<WeekProps, "open" | "onOpen" | "onMove"> {
  const { across, columns, start, end } = arrange(shown.entries, shown.days, format);
  const today = format.dayKey(now);
  const plan = new Map(shown.plan.map((day) => [day.day, day]));
  const headOf = (day: string) => {
    const long = shown.over.find((each) => each.day === day);
    const spare = plan.get(day)?.spare_minutes ?? null;
    const on = awayOn(day, shown, format);
    const travels = on?.kind === "away" && on.away.travel_days.includes(day);
    if (!shown.unsure && !long && travels && day >= today) return "Travel day";
    if (shown.unsure || (!long && spare === null)) return undefined;
    return long ? overtimeOf(long) : spareOf(spare ?? 0);
  };
  return {
    times: (from, to) => `${format.timeOfDay(from)} to ${format.timeOfDay(to)}`,
    start,
    end,
    hours: Array.from({ length: end - start - 1 }, (_, n) => ({
      at: start + n + 1,
      label: format.hour(start + n + 1),
    })),
    across: across.map(({ entry, ...place }): AcrossEntry => ({
      ...drawn(entry, shown, format, now),
      ...place,
    })),
    days: shown.days.map((day, n) => ({
      day,
      name: format.columnDay(day).name,
      label: dayName(format, day),
      today: day === today,
      weekend: isWeekend(day),
      now: day === today ? format.clock(now) : undefined,
      muted: shown.unsure && day >= today,
      spare: headOf(day),
      bands: [
        ...offBands(day, shown, format),
        ...bandsOf(day, plan.get(day), shown.windowsBy ?? format),
      ],
      mark: markOf(day, shown, format),
      entries: (columns[n] ?? []).map(({ entry, ...place }): TimedEntry => ({
        ...drawn(entry, shown, format, now),
        ...place,
      })),
    })),
  };
}

// What the calendar component is given: the entries arranged on the days shown, with their words.

import type { AcrossEntry, Band, TimedEntry, WeekEntry, WeekProps } from "@/components/week";
import type { Formatter } from "@/lib/format";
import { arrange, type Clash, clockOn, daysOf, type Entry, timesOf } from "./arrange";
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

/** Its windows, by the clock. */
const bandsOf = (day: string, plan: PlanDay | undefined, format: Formatter): Band[] =>
  (plan?.windows ?? []).map(({ window_id: id, name, starts_at, ends_at }) => ({
    id: `${id} ${starts_at}`,
    name,
    ...clockOn({ starts: starts_at, ends: ends_at }, day, format),
  }));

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
      bands: bandsOf(day, plan.get(day), format),
      entries: (columns[n] ?? []).map(({ entry, ...place }): TimedEntry => ({
        ...drawn(entry, shown, format, now),
        ...place,
      })),
    })),
  };
}

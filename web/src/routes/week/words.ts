// The Week's words: what an event and a block are called, when they are, and what stops a calendar.

import type { Schemas } from "@/api/client";
import type { Formatter } from "@/lib/format";
import { length } from "@/routes/projects/words";
import type { Problem } from "@/routes/settings/account-words";
import { daysOf, type Entry, timesOf } from "./arrange";
import { bandName } from "@/routes/trips/words";
import { addDays, type Calendar } from "./data";

/** How you go. */
export const MODE: Record<Schemas["TravelMode"], string> = {
  bike: "Bike",
  transit: "Public transport",
  driving: "Car",
  walking: "On foot",
  taxi: "Taxi",
};

/** The time left on a day: "1 h 20 spare". */
export const spareOf = (minutes: number) =>
  minutes > 0 ? `${length(minutes)} spare` : "No time spare";

const OFF = { time_off: "Time off", holiday: "Public holiday" } as const;

/** One without a title, as a calendar shared as free or busy gives them. */
export function nameOf(entry: Entry): string {
  if (entry.kind === "jess") return entry.block.title;
  if (entry.kind === "ghost") return entry.ghost.title;
  if (entry.kind === "away") return bandName(entry.away);
  if (entry.kind === "off")
    return [OFF[entry.off.why], entry.off.title.trim()].filter(Boolean).join(", ");
  if (entry.kind === "travel") return entry.trip.mode ? MODE[entry.trip.mode] : "Travel";
  return entry.event.title.trim() || (entry.event.busy ? "Busy" : "No title");
}

const NOON = 12 * 60;

/** "Thursday 17/12", for a day given as YYYY-MM-DD. */
export const dayName = (format: Formatter, day: string) => format.longDay(format.moment(day, NOON));

/** On its day: "09:00 to 10:00", "All day". */
export function hoursOf(entry: Entry, format: Formatter): string {
  const times = timesOf(entry);
  return times ? `${format.time(times.starts)} to ${format.time(times.ends)}` : "All day";
}

/** In full: "Thursday 17/12, 09:00 to 10:00", "Thursday 17/12 to Friday 18/12", or both days with their times. */
export function whenOf(entry: Entry, format: Formatter): string {
  const { first, last } = daysOf(entry, format);
  const [from, to] = [dayName(format, first), dayName(format, last)];
  const times = timesOf(entry);
  if (first === last) return `${from}, ${times ? hoursOf(entry, format) : "all day"}`;
  if (!times) return `${from} to ${to}`;
  if (entry.kind === "off") return `${from} to ${to}`;
  const end = `${dayName(format, format.dayKey(times.ends))} ${format.time(times.ends)}`;
  return `${from} ${format.time(times.starts)} to ${end}`;
}

/** The time something was read: "08:12 today", "08:12 on Tue 22/12". */
export function readAt(format: Formatter, at: string, now: Date): string {
  const day = format.day(at, now);
  const known = day === "Today" || day === "Yesterday";
  return `${format.time(at)} ${known ? day.toLowerCase() : `on ${day}`}`;
}

/** "This week", "Next week", "Last week", else by its first day. */
export function weekName(format: Formatter, first: string, thisWeek: string): string {
  if (first === thisWeek) return "This week";
  if (first === addDays(thisWeek, 7)) return "Next week";
  if (first === addDays(thisWeek, -7)) return "Last week";
  return `Week of ${format.date(format.moment(first, NOON))}`;
}

/** The calendars of one account that can't be read, or some of them, and why. */
export interface Unread {
  connection: string;
  problem: Problem;
  /** "I can't read your Family calendar." */
  title: string;
  /** Of when what is shown is, null when none was ever read. */
  since: string | null;
  many: boolean;
}

/** Each account's calendars that can't be read, together for one reason. */
export function unreadOf(calendars: readonly Calendar[]): Unread[] {
  const groups = new Map<string, Calendar[]>();
  for (const calendar of calendars) {
    if (!calendar.problem) continue;
    const key = `${calendar.connection_id} ${calendar.problem}`;
    groups.set(key, [...(groups.get(key) ?? []), calendar]);
  }
  return [...groups.values()].flatMap((group) => {
    const [first] = group;
    if (!first?.problem) return [];
    const whole =
      group.length > 1 &&
      group.length === calendars.filter((c) => c.connection_id === first.connection_id).length;
    const names = group.map((calendar) => calendar.name).join(", ");
    const what = whole
      ? `the calendars of ${first.account}`
      : `your ${names} calendar${group.length > 1 ? "s" : ""}`;
    const read = group.flatMap((calendar) => calendar.last_read_at ?? []).sort();
    return [
      {
        connection: first.connection_id,
        problem: first.problem,
        title: `I can't read ${what}.`,
        since: read[0] ?? null,
        many: group.length > 1,
      },
    ];
  });
}

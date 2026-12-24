// The Week's words: what an event and a block are called, when they are, and what stops a calendar.

import type { Schemas } from "@/api/client";
import type { Formatter } from "@/lib/format";
import { daysOf, type Entry, timesOf } from "./arrange";
import { addDays, type Calendar } from "./data";

export type Problem = Schemas["Problem"];

/** One without a title, as a calendar shared as free or busy gives them. */
export function nameOf(entry: Entry): string {
  if (entry.kind === "jess") return entry.block.title;
  return entry.event.title.trim() || (entry.event.busy ? "Busy" : "No title");
}

/** "Thursday 17/12", for a day given as YYYY-MM-DD. */
export const dayName = (format: Formatter, day: string) => format.longDay(`${day}T12:00:00`);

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
  return `Week of ${format.date(`${first}T12:00:00`)}`;
}

export const WHY: Record<Problem, string> = {
  not_signed_in: "I'm not signed in to it.",
  sign_in_ended: "Its sign-in ended.",
  client_refused: "Google refuses its app's client ID or secret.",
  permission_missing: "A permission was left out at the sign-in.",
  api_switched_off: "Calendars are switched off in its Google app.",
  refused_by_organization: "Its organization doesn't allow it.",
  rate_limited: "Google asked me to wait.",
  unreachable: "Google isn't answering.",
  calendar_closed: "Google doesn't let this account read it any more.",
};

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

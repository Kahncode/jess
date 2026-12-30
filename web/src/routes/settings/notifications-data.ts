// What Settings, Notifications reads (features §22): what you turned down, the quiet hours your windows leave, the times
// of your check-ins, and which devices take notifications.

import { api, dataOf, type Schemas } from "@/api/client";
import type { Formatter } from "@/lib/format";
import { liveQuery } from "@/shell/live";

export type QuietTime = Schemas["QuietTime"];
export type DevicePush = Schemas["DevicePush"];

export const lessQuery = liveQuery({
  queryKey: ["notifications", "less"],
  queryFn: async () => dataOf(await api.GET("/api/notifications/less")),
  tables: ["less_of_this"],
});

export const quietQuery = liveQuery({
  queryKey: ["notifications", "quiet"],
  queryFn: async () => dataOf(await api.GET("/api/notifications/quiet")),
  tables: ["windows", "time_ranges", "settings"],
});

/** What starts the key of every query on push. */
export const PUSH_KEY = ["push"];

/** Whether this device gets notifications. */
export const pushHereQuery = liveQuery({
  queryKey: [...PUSH_KEY, "here"],
  queryFn: async () => dataOf(await api.GET("/api/push")).on,
  tables: ["change_sets"],
});

export const pushDevicesQuery = liveQuery({
  queryKey: [...PUSH_KEY, "devices"],
  queryFn: async () => dataOf(await api.GET("/api/push/devices")),
  tables: ["change_sets"],
});

export interface QuietLine {
  days: string;
  times: string;
  /** Said of the one now or tonight. */
  note: string | null;
}

const WEEKDAYS = "0,1,2,3,4";
const WEEKEND = "5,6";
const EVERY_DAY = "0,1,2,3,4,5,6";
// Monday is 0
const weekday = (at: Date) => (at.getDay() + 6) % 7;

/** "Weekdays", "Mon to Thu", "Mon, Wed": the days it begins on. */
function daysText(format: Formatter, days: readonly number[]): string {
  const known: Record<string, string> = {
    [WEEKDAYS]: "Weekdays",
    [WEEKEND]: "Weekends",
    [EVERY_DAY]: "Every day",
  };
  const all = known[days.join(",")];
  if (all) return all;
  const names = days.map((day) => format.weekdayName(day, "short"));
  const [first = 0] = days;
  const row = days.length > 2 && days.every((day, at) => day === first + at);
  return row ? `${names[0] ?? ""} to ${names.at(-1) ?? ""}` : names.join(", ");
}

/** The same time on the clock, so many days later. */
function daysAfter(at: Date, days: number): Date {
  const later = new Date(at);
  later.setDate(later.getDate() + days);
  return later;
}

/** "Mon 07:00", or "Mon 04/01 07:00" when the next Monday from then is another. */
function dayAndTime(format: Formatter, at: Date, from: Date): string {
  const near = at < daysAfter(from, 7);
  const day = near ? format.weekdayName(weekday(at), "short") : format.shortDay(at);
  return `${day} ${format.time(at)}`;
}

function timesText(format: Formatter, { starts_at, ends_at }: QuietTime): string {
  const [starts, ends] = [new Date(starts_at), new Date(ends_at)];
  // From a day later on, the hour alone would be read as the first one after the start
  const far = ends >= daysAfter(starts, 1);
  return `${format.time(starts)} to ${far ? dayAndTime(format, ends, starts) : format.time(ends)}`;
}

/** The hour alone is read as today's, or the next morning's. */
function isSoon(format: Formatter, ends: Date, now: Date): boolean {
  if (format.dayKey(ends) === format.dayKey(now)) return true;
  return ends < daysAfter(now, 1) && format.clock(ends) < 12;
}

function noteOf(format: Formatter, { starts_at, ends_at }: QuietTime, now: Date): string | null {
  if (new Date(starts_at) <= now) {
    const ends = new Date(ends_at);
    const until = isSoon(format, ends, now) ? format.time(ends) : dayAndTime(format, ends, now);
    return `Now, until ${until}`;
  }
  return format.day(starts_at, now) === "Today" ? `Today from ${format.time(starts_at)}` : null;
}

/** The week's quiet hours, the days that have the same ones together, from Monday. */
export function quietLines(format: Formatter, times: readonly QuietTime[], now: Date): QuietLine[] {
  const lines = new Map<string, { days: Set<number>; note: string | null }>();
  for (const time of times) {
    const text = timesText(format, time);
    const line = lines.get(text) ?? { days: new Set<number>(), note: null };
    line.days.add(weekday(new Date(time.starts_at)));
    line.note ??= noteOf(format, time, now);
    lines.set(text, line);
  }
  return [...lines]
    .map(([text, { days, note }]) => ({ times: text, note, on: [...days].sort((a, b) => a - b) }))
    .sort((a, b) => (a.on[0] ?? 0) - (b.on[0] ?? 0))
    .map(({ on, ...line }) => ({ ...line, days: daysText(format, on) }));
}

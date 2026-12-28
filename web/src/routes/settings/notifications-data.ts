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

export const ritualsQuery = liveQuery({
  queryKey: ["rituals"],
  queryFn: async () => dataOf(await api.GET("/api/rituals")),
  tables: ["change_sets"],
});

export const pushDevicesQuery = liveQuery({
  queryKey: ["push", "devices"],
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

function timesText(format: Formatter, { starts_at, ends_at }: QuietTime): string {
  const starts = new Date(starts_at);
  const next = new Date(starts.getFullYear(), starts.getMonth(), starts.getDate() + 2);
  const ends = new Date(ends_at);
  // Over the weekend, the hour alone would be of the next morning
  const day = ends >= next ? `${format.weekdayName(weekday(ends), "short")} ` : "";
  return `${format.time(starts_at)} to ${day}${format.time(ends_at)}`;
}

function noteOf(format: Formatter, { starts_at, ends_at }: QuietTime, now: Date): string | null {
  if (new Date(starts_at) <= now) return `Now, until ${format.time(ends_at)}`;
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

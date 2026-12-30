// How an item repeats, in Jess's words (voice-patterns.md, Repeats and reminders), and moving a day by some units. Days
// are YYYY-MM-DD; a day of the month a month doesn't have falls on its last day, as the series do (tech §3.2).

import type { Schemas } from "@/api/client";
import type { Formatter } from "@/lib/format";
import { type End, LAST, type MonthDay, readRule } from "./repeat-rule";
import { timesWords } from "./repeat-times";
import { listed } from "./when/words";
import { ordinal } from "./words";

export type Unit = Schemas["Unit"];
export type Series = Schemas["SeriesView"];
export type Occurrence = Schemas["OccurrenceView"];

export const UNITS: { id: Unit; label: string; one: string }[] = [
  { id: "days", label: "days", one: "a day" },
  { id: "weeks", label: "weeks", one: "a week" },
  { id: "months", label: "months", one: "a month" },
  { id: "years", label: "years", one: "a year" },
];

const DAY_MS = 24 * 60 * 60 * 1000;

const toTime = (day: string) => Date.parse(`${day}T00:00:00Z`);
const toDay = (time: number) => new Date(time).toISOString().slice(0, 10);

/** `day` moved by `count` units: a day of the month the month lacks falls on its last day. */
export function addUnits(day: string, count: number, unit: Unit): string {
  if (unit === "days" || unit === "weeks")
    return toDay(toTime(day) + count * (unit === "weeks" ? 7 : 1) * DAY_MS);
  const [year = 0, month = 1, date = 1] = day.split("-").map(Number);
  const months = month - 1 + count * (unit === "years" ? 12 : 1);
  const last = new Date(Date.UTC(year, months + 1, 0)).getUTCDate();
  return toDay(Date.UTC(year, months, Math.min(date, last)));
}

/** A day as a sentence says it: Sun 20/12 this year, 14/12/28 in another. */
export function onDay(format: Formatter, day: string, now: Date = new Date()): string {
  const noon = `${day}T12:00:00`;
  return format.dayKey(noon).slice(0, 4) === format.dayKey(now).slice(0, 4)
    ? format.shortDay(noon)
    : format.date(noon);
}

/** A local time of day, 10:00:00, as the formatter writes it. */
export const clock = (format: Formatter, at: string) => format.time(`2000-01-01T${at}`);

/** "2 years", "a month": how many units. */
export function units(every: number, unit: Unit): string {
  const found = UNITS.find((u) => u.id === unit);
  if (every === 1) return found?.one ?? unit;
  return `${String(every)} ${found?.label ?? unit}`;
}

const upper = (text: string) => (text[0] ?? "").toUpperCase() + text.slice(1);

const NTH: Record<number, string> = {
  1: "first",
  2: "second",
  3: "third",
  4: "fourth",
  [LAST]: "last",
};
export const NTHS = [1, 2, 3, 4, LAST].map((nth) => ({ nth, word: NTH[nth] ?? "" }));

/** A month by its number, 1 being January: "March". */
export const monthName = (format: Formatter, month: number) =>
  format.month(`2026-${String(month).padStart(2, "0")}-01`);

/** "weekdays", "Tuesday and Thursday". */
function daysOf(format: Formatter, days: readonly number[]): string {
  if (days.join() === "0,1,2,3,4") return "weekdays";
  return listed(days.map((day) => format.weekdayName(day, "long")));
}

/** "the first Monday", "the 15th and last day". */
function dayOf(format: Formatter, day: MonthDay): string {
  if (day.by === "weekday")
    return `the ${NTH[day.nth] ?? ""} ${format.weekdayName(day.weekday, "long")}`;
  return `the ${listed(day.dates.map((date) => (date === LAST ? "last day" : ordinal(date))))}`;
}

/** How often a schedule comes: "Every 2 years", "Every Sunday", "The first Monday of March and September"; "On a
 * schedule" for a rule that says more than the form can. */
export function howOften(format: Formatter, series: Pick<Series, "rule" | "starts_on">): string {
  const rule = readRule(series.rule ?? "");
  if (!rule) return "On a schedule";
  const { every, unit, days, day } = rule;
  const months = listed(rule.months.map((month) => monthName(format, month)));
  if (every > 1) {
    const on = days.length ? daysOf(format, days) : day && dayOf(format, day);
    return `Every ${units(every, unit)}${on ? ` on ${on}` : ""}${months ? ` of ${months}` : ""}`;
  }
  if (day) return `${upper(dayOf(format, day))} of ${months || "each month"}`;
  if (days.length === 7) return "Every day";
  if (days.length) return `Every ${daysOf(format, days).replace(/^weekdays$/, "weekday")}`;
  if (unit === "weeks") return `Every ${format.weekday(`${series.starts_on}T12:00:00`)}`;
  return `Every ${unit.slice(0, -1)}`;
}

/** ", 10 times", ", until 31/12/27"; nothing when it never ends. */
function endWords(format: Formatter, end: End, now: Date): string {
  if (end.by === "never") return "";
  if (end.by === "date") return `, until ${onDay(format, end.on, now)}`;
  return end.times === 1 ? ", once" : `, ${String(end.times)} times`;
}

/** In the Times heading: "Every 2 years", "12 months after the last". */
export function shortRepeat(format: Formatter, series: Series): string {
  if (series.kind === "after_done")
    return `${upper(units(series.every ?? 1, series.unit ?? "days"))} after the last`;
  return howOften(format, series);
}

/** Whether it comes at several times of its days, so a day alone doesn't say which. */
export const severalADay = (series: Series | null) => (series?.times.length ?? 0) > 1;

/** The Repeats fact: "Every 2 years, from 14/12/24", "Every weekday at 08:00 and 20:00", "Every day, every 3 hours from
 * 09:00 to 18:00", "The last day of each month, 10 times", "12 months after you last did it". */
export function repeatsFact(format: Formatter, series: Series, now: Date = new Date()): string {
  const times = timesWords(format, series.times);
  const at = times && `${times.startsWith("every") ? "," : ""} ${times}`;
  if (series.kind === "after_done")
    return `${upper(units(series.every ?? 1, series.unit ?? "days"))} after you last did it${at && `,${at}`}`;
  const rule = readRule(series.rule ?? "");
  // Where its dates come from, when neither the words nor chosen days say it
  const counted = rule && rule.every > 1 && !rule.days.length && !rule.day;
  const from = counted ? `, from ${onDay(format, series.starts_on, now)}` : "";
  return `${howOften(format, series)}${at}${from}${rule ? endWords(format, rule.end, now) : ""}`;
}

export const MISSED_WORDS = {
  still_needed: "If it's missed, it stays until done.",
  skip: "A missed one is skipped.",
} as const;

/** How long after `due` a day came: "3 months", "2 weeks", "a day"; null when it came on time or before. */
export function lateBy(due: string, day: string): string | null {
  if (day <= due) return null;
  let months = 0;
  while (addUnits(due, months + 1, "months") <= day) months += 1;
  if (months >= 12) return units(Math.floor(months / 12), "years");
  if (months > 0) return units(months, "months");
  const days = Math.round((toTime(day) - toTime(due)) / DAY_MS);
  return days >= 7 ? units(Math.floor(days / 7), "weeks") : units(days, "days");
}

/** When it was last done: the day of its latest done occurrence. */
export function lastDone(format: Formatter, occurrences: readonly Occurrence[]): string | null {
  const done = occurrences
    .map((o) => o.done_at)
    .filter((at): at is string => at !== null)
    .sort()
    .at(-1);
  return done ? format.dayKey(done) : null;
}

/** Whether an open one is late: past its time, or its day when it has none. */
export function isLate(format: Formatter, occurrence: Occurrence, now: Date = new Date()): boolean {
  if (occurrence.status !== "open") return false;
  if (occurrence.due_time) return Date.parse(occurrence.due_at) < now.getTime();
  return occurrence.due_on < format.dayKey(now);
}

/** The open one to come next: the first not late, else the oldest. */
export function nextOpen(
  format: Formatter,
  occurrences: readonly Occurrence[],
  now: Date = new Date(),
): Occurrence | null {
  const open = occurrences
    .filter((o) => o.status === "open")
    .sort((a, b) => a.due_at.localeCompare(b.due_at));
  return open.find((o) => !isLate(format, o, now)) ?? open[0] ?? null;
}

/** Said back once it repeats: "Every 2 years, from 14/12/24. Next: 14/12/28. If it's missed, it stays until done." */
export function repeatLine(format: Formatter, repeat: Schemas["Repeating"], now = new Date()) {
  const { series } = repeat;
  if (!series) return "It doesn't repeat any more";
  const next = nextOpen(format, repeat.occurrences, now);
  const day =
    next && (severalADay(series) ? whenOf(format, next, now) : onDay(format, next.due_on, now));
  if (series.kind === "after_done")
    return `${repeatsFact(format, series, now)}.${day ? ` Next: about ${day}.` : ""}`;
  const missed = MISSED_WORDS[series.if_missed ?? "still_needed"];
  return `${repeatsFact(format, series, now)}.${day ? ` Next: ${day}.` : ""} ${missed}`;
}

/** A day, and the time of it if it has one: "Sun 20/12, 10:00", "14/12/28". */
export function dayAndTime(
  format: Formatter,
  day: string,
  at: string | null,
  now: Date = new Date(),
): string {
  const said = onDay(format, day, now);
  return at ? `${said}, ${clock(format, at)}` : said;
}

/** When one occurrence is due. */
export const whenOf = (format: Formatter, occurrence: Occurrence, now: Date = new Date()) =>
  dayAndTime(format, occurrence.due_on, occurrence.due_time, now);

/** A repeating item's state, from its current time: "Late since Mon 14/12, 08:00. Still needed", "Next about 05/10/27". */
export function repeatState(
  format: Formatter,
  item: { repeat: Schemas["Repeating"]; occurrence: Occurrence | null },
  now: Date = new Date(),
): { late: boolean; words: string } | null {
  const { series } = item.repeat;
  const current = item.occurrence;
  if (!series || !current) return null;
  if (isLate(format, current, now)) {
    const still = series.kind === "schedule" && series.if_missed !== "skip" ? ". Still needed" : "";
    return { late: true, words: `Late since ${whenOf(format, current, now)}${still}` };
  }
  if (series.kind === "after_done")
    return { late: false, words: `Next about ${onDay(format, current.due_on, now)}` };
  return { late: false, words: whenOf(format, current, now) };
}

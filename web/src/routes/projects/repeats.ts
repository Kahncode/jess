// How an item repeats, in Jess's words (voice-patterns.md, Repeats and reminders), and the date math the Repeat form
// says back before it is saved. Days are YYYY-MM-DD; a day of the month a month doesn't have falls on its last day, as
// the series do (tech §3.2).

import type { Schemas } from "@/api/client";
import type { Formatter } from "@/lib/format";

export type Unit = Schemas["Unit"];
export type Series = Schemas["SeriesView"];
export type Occurrence = Schemas["OccurrenceView"];

export const UNITS: { id: Unit; label: string; one: string }[] = [
  { id: "days", label: "days", one: "a day" },
  { id: "weeks", label: "weeks", one: "a week" },
  { id: "months", label: "months", one: "a month" },
  { id: "years", label: "years", one: "a year" },
];

const FREQ: Record<Unit, string> = {
  days: "DAILY",
  weeks: "WEEKLY",
  months: "MONTHLY",
  years: "YEARLY",
};
const DAY_MS = 24 * 60 * 60 * 1000;

/** The rule of "every 2 years": `FREQ=YEARLY;INTERVAL=2`. */
export function ruleFor(every: number, unit: Unit): string {
  return every === 1 ? `FREQ=${FREQ[unit]}` : `FREQ=${FREQ[unit]};INTERVAL=${String(every)}`;
}

/** How often a rule repeats, if it says no more than that: a rule with days or an end of its own is null. */
export function everyOf(rule: string): { every: number; unit: Unit } | null {
  const parts = new Map(
    rule
      .toUpperCase()
      .replace(/^RRULE:/, "")
      .split(";")
      .map((part) => part.split("=") as [string, string]),
  );
  const unit = UNITS.find((u) => FREQ[u.id] === parts.get("FREQ"))?.id;
  const every = Number(parts.get("INTERVAL") ?? "1");
  const known = [...parts.keys()].every((name) => ["FREQ", "INTERVAL", "WKST"].includes(name));
  if (!unit || !known || !Number.isInteger(every) || every < 1) return null;
  return { every, unit };
}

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

/** The first `count` days, on or after `from`, of a schedule every so many units from `startsOn`. */
export function datesFrom(
  startsOn: string,
  every: number,
  unit: Unit,
  from: string,
  count: number,
): string[] {
  const found: string[] = [];
  const span = unit === "days" ? every : unit === "weeks" ? every * 7 : 0;
  // Days and weeks jump straight to `from`; months and years start a step before it
  const behind = Math.max(0, toTime(from) - toTime(startsOn)) / DAY_MS;
  const longest = every * (unit === "years" ? 366 : 31);
  let step = span ? Math.ceil(behind / span) : Math.max(0, Math.floor(behind / longest) - 1);
  while (found.length < count) {
    const day = addUnits(startsOn, step * every, unit);
    if (day >= from) found.push(day);
    step += 1;
  }
  return found;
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

/** How often a schedule comes: "Every 2 years", "Every Sunday", "Every day"; "On a schedule" for a rule of its own. */
export function howOften(format: Formatter, series: Pick<Series, "rule" | "starts_on">): string {
  const found = everyOf(series.rule ?? "");
  if (!found) return "On a schedule";
  const { every, unit } = found;
  if (every > 1) return `Every ${units(every, unit)}`;
  if (unit === "weeks") return `Every ${format.weekday(`${series.starts_on}T12:00:00`)}`;
  return `Every ${unit.slice(0, -1)}`;
}

/** In the Times heading: "Every 2 years", "12 months after the last". */
export function shortRepeat(format: Formatter, series: Series): string {
  if (series.kind === "after_done")
    return `${upper(units(series.every ?? 1, series.unit ?? "days"))} after the last`;
  return howOften(format, series);
}

/** The Repeats fact: "Every 2 years, from 14/12/24", "Every Sunday at 10:00", "12 months after you last did it". */
export function repeatsFact(format: Formatter, series: Series, now: Date = new Date()): string {
  if (series.kind === "after_done")
    return `${upper(units(series.every ?? 1, series.unit ?? "days"))} after you last did it`;
  const often = howOften(format, series);
  const at = series.at ? ` at ${clock(format, series.at)}` : "";
  const weekday = !/\d/.test(often);
  return weekday ? `${often}${at}` : `${often}${at}, from ${onDay(format, series.starts_on, now)}`;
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
  const day = next ? onDay(format, next.due_on, now) : null;
  if (series.kind === "after_done")
    return `${repeatsFact(format, series, now)}.${day ? ` Next: about ${day}.` : ""}`;
  const missed = MISSED_WORDS[series.if_missed ?? "still_needed"];
  return `${repeatsFact(format, series, now)}.${day ? ` Next: ${day}.` : ""} ${missed}`;
}

/** A time of one occurrence: "Sun 20/12, 10:00", "14/12/28". */
export function whenOf(format: Formatter, occurrence: Occurrence, now: Date = new Date()): string {
  const day = onDay(format, occurrence.due_on, now);
  return occurrence.due_time ? `${day}, ${clock(format, occurrence.due_time)}` : day;
}

/** A repeating item's state, from its current time: "Late since Mon 14/12. Still needed", "Next about 05/10/27". */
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
    return { late: true, words: `Late since ${onDay(format, current.due_on, now)}${still}` };
  }
  if (series.kind === "after_done")
    return { late: false, words: `Next about ${onDay(format, current.due_on, now)}` };
  return { late: false, words: whenOf(format, current, now) };
}

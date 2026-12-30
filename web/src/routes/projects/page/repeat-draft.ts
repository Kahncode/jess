// What the Repeat form holds, from how the item repeats now to what is sent. What is rarer than "every so often, from a
// date" is null until it is asked for.

import type { Schemas } from "@/api/client";
import { minutesOf, timeText } from "@/lib/hours";
import type { Detail } from "../data";
import { type End, LAST, type MonthDay, readRule, writeRule } from "../repeat-rule";
import { everyHours, readHours } from "../repeat-times";
import type { Unit } from "../repeats";
import type { Repeat } from "../time-writes";

export type OnSchedule = Schemas["OnSchedule"];
export type IfMissed = "still_needed" | "skip";

/** When it ends, as typed: both kept while you go from one to the other. */
export interface Ends {
  by: End["by"];
  on: string;
  times: string;
}

/** Every so many hours between two times, as typed. */
export interface HoursTyped {
  every: string;
  from: string;
  to: string;
}

export interface Values {
  kind: Repeat["kind"];
  every: string;
  unit: Unit;
  from: string;
  /** Its times of day, "18:00", one left empty not counted; null: some time that day. After it's done, the first. */
  at: string[] | null;
  /** A schedule's times said as every so many hours, in place of `at`. */
  hours: HoursTyped | null;
  /** Weeks: the days pressed, 0 being Monday. */
  days: number[] | null;
  /** Months and years: which days. */
  day: MonthDay | null;
  /** Years: the months pressed, 1 being January. */
  months: number[];
  ends: Ends | null;
  ifMissed: IfMissed;
  /** Null: its times follow where you are. */
  zone: string | null;
}

export type SetValues = (changes: Partial<Values>) => void;

const partsOf = (day: string) => day.split("-").map(Number) as [number, number, number];

/** The day of the week a day falls on, 0 being Monday. */
export const weekdayOf = (day: string) => (new Date(`${day}T00:00:00Z`).getUTCDay() + 6) % 7;

/** The month of a day, 1 being January. */
export const monthOf = (day: string) => partsOf(day)[1];

/** The day a date falls on in its month: the 14th, or the second Monday. While there is no date, the first. */
export function dayFrom(from: string, by: MonthDay["by"]): MonthDay {
  if (!from) return by === "dates" ? { by, dates: [1] } : { by, nth: 1, weekday: 0 };
  const date = partsOf(from)[2];
  if (by === "dates") return { by, dates: [date] };
  const nth = Math.ceil(date / 7);
  return { by, nth: nth > 4 ? LAST : nth, weekday: weekdayOf(from) };
}

function endsOf(end: End | undefined): Ends | null {
  if (!end || end.by === "never") return null;
  return {
    by: end.by,
    on: end.by === "date" ? end.on : "",
    times: end.by === "times" ? String(end.times) : "10",
  };
}

/** The form as the item repeats now, or every week from today. */
export function initial(item: Detail, today: string): Values {
  const series = item.repeat.series;
  const rule = series?.rule ? readRule(series.rule) : null;
  const times = series?.times.map((at) => at.slice(0, 5)) ?? [];
  const hours = readHours(times);
  return {
    kind: series?.kind ?? "schedule",
    every: String(series?.every ?? rule?.every ?? 1),
    unit: series?.unit ?? rule?.unit ?? "weeks",
    from: series?.kind === "schedule" ? series.starts_on : today,
    at: times.length ? times : null,
    hours: hours && { ...hours, every: String(hours.every) },
    days: rule?.days.length ? rule.days : null,
    day: rule?.day ?? null,
    months: rule?.months ?? [],
    ends: endsOf(rule?.end),
    ifMissed: series?.if_missed ?? "still_needed",
    zone: series?.zone_mode === "fixed" ? series.time_zone : null,
  };
}

function endOf(ends: Ends | null): End {
  if (ends?.by === "date") return { by: "date", on: ends.on };
  if (ends?.by === "times") return { by: "times", times: Number(ends.times) };
  return { by: "never" };
}

const isCount = (text: string) => /^\d+$/.test(text) && Number(text) >= 1;

/** The times it comes at on each of its days, as typed, each once: none, some time that day. */
export function timesOf({ at, hours }: Values): string[] {
  if (!hours) return [...new Set((at ?? []).filter(Boolean))];
  return isCount(hours.every) ? everyHours({ ...hours, every: Number(hours.every) }) : [];
}

const zoneOf = ({ zone }: Values) =>
  zone ? { zone_mode: "fixed" as const, time_zone: zone } : { zone_mode: "follows_me" as const };

const toApi = (time: string) => `${time}:00`;

function toSchedule(values: Values): OnSchedule {
  const { unit, day, months } = values;
  const rule = {
    every: Number(values.every),
    unit,
    days: values.days ?? [],
    months,
    day,
    end: endOf(values.ends),
  };
  return {
    kind: "schedule",
    rule: writeRule(rule, values.from),
    starts_on: values.from,
    times: timesOf(values).map(toApi),
    if_missed: values.ifMissed,
    ...zoneOf(values),
  };
}

export function toRepeat(values: Values): Repeat {
  if (values.kind === "schedule") return toSchedule(values);
  const [at] = values.at ?? [];
  const { every, unit } = values;
  return {
    kind: "after_done",
    every: Number(every),
    unit,
    at: at ? toApi(at) : null,
    ...zoneOf(values),
  };
}

/** The schedule, once everything in it is typed; null before, such as a year with two of its digits. */
export function wholeSchedule(values: Values): OnSchedule | null {
  const { ends } = values;
  const ended =
    !ends || ends.by === "never" || (ends.by === "date" ? ends.on !== "" : isCount(ends.times));
  const timed = !values.hours || timesOf(values).length > 0;
  return isCount(values.every) && values.from >= "1900" && ended && timed
    ? toSchedule(values)
    : null;
}

/** The most times a day the API takes: as many as its hours. */
const MOST = 24;
const LAST_HOUR = 23 * 60;

/** Four hours after the last one, or at 23:00. */
function another(times: readonly string[]): string {
  const last = times.findLast(Boolean) ?? "05:00";
  return timeText(Math.min(minutesOf(last) + 4 * 60, LAST_HOUR));
}

/** What can be asked of its times, and going back to none. */
export function timeLinks(values: Values): [string, Partial<Values>][] {
  const { kind, at, hours } = values;
  const none: [string, Partial<Values>] = ["No set time", { at: null, hours: null }];
  if (kind === "schedule" && hours)
    return [["Choose each time", { at: timesOf(values), hours: null }], none];
  if (!at) return [["Set a time", { at: ["09:00"] }]];
  if (kind !== "schedule") return [none];
  const [from = ""] = at;
  const between = { every: "3", from: from || "09:00", to: from > "18:00" ? "23:00" : "18:00" };
  const links: [string, Partial<Values>][] = [["Every few hours", { hours: between }], none];
  return at.length < MOST ? [["Add a time", { at: [...at, another(at)] }], ...links] : links;
}

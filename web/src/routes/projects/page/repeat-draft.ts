// What the Repeat form holds, from how the item repeats now to what is sent. What is rarer than "every so often, from a
// date" is null until it is asked for.

import type { Schemas } from "@/api/client";
import type { Detail } from "../data";
import { type End, LAST, type MonthDay, readRule, writeRule } from "../repeat-rule";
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

export interface Values {
  kind: Repeat["kind"];
  every: string;
  unit: Unit;
  from: string;
  /** Its time of day, "18:00"; null or empty: some time that day. */
  at: string | null;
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
  return {
    kind: series?.kind ?? "schedule",
    every: String(series?.every ?? rule?.every ?? 1),
    unit: series?.unit ?? rule?.unit ?? "weeks",
    from: series?.kind === "schedule" ? series.starts_on : today,
    at: series?.at?.slice(0, 5) ?? null,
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

const shared = (values: Values) => ({
  at: values.at ? `${values.at}:00` : null,
  ...(values.zone
    ? { zone_mode: "fixed" as const, time_zone: values.zone }
    : { zone_mode: "follows_me" as const }),
});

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
    if_missed: values.ifMissed,
    ...shared(values),
  };
}

export const toRepeat = (values: Values): Repeat =>
  values.kind === "schedule"
    ? toSchedule(values)
    : { kind: "after_done", every: Number(values.every), unit: values.unit, ...shared(values) };

const isCount = (text: string) => /^\d+$/.test(text) && Number(text) >= 1;

/** The schedule, once everything in it is typed; null before, such as a year with two of its digits. */
export function wholeSchedule(values: Values): OnSchedule | null {
  const { ends } = values;
  const ended =
    !ends || ends.by === "never" || (ends.by === "date" ? ends.on !== "" : isCount(ends.times));
  return isCount(values.every) && values.from >= "1900" && ended ? toSchedule(values) : null;
}

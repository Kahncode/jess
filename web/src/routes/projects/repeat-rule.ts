// The rule of a schedule (RFC 5545, tech §3.2) as the Repeat form sets it and the words say it: how often, on which
// days, in which months, and when it ends. Its dates are never worked out here: the server gives them.

import type { Schemas } from "@/api/client";

type Unit = Schemas["Unit"];

/** Which days of a month: some of its dates, -1 being the last, or its first (1) to fourth, or last (-1), weekday. */
export type MonthDay =
  { by: "dates"; dates: number[] } | { by: "weekday"; nth: number; weekday: number };

export type End = { by: "never" } | { by: "date"; on: string } | { by: "times"; times: number };

export interface Rule {
  every: number;
  unit: Unit;
  /** Of a weekly one, 0 being Monday; none, the day of the week it starts on. */
  days: number[];
  /** Of a yearly one with days of its own, 1 being January. */
  months: number[];
  /** Of a monthly or yearly one; null, the day it starts on. */
  day: MonthDay | null;
  end: End;
}

const FREQ: Record<Unit, string> = {
  days: "DAILY",
  weeks: "WEEKLY",
  months: "MONTHLY",
  years: "YEARLY",
};
const DAYS = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"];
/** The last day of a month, or the last of a weekday in it. */
export const LAST = -1;

/** In the order of a month: its last day after every other. */
const inOrder = (dates: readonly number[]) =>
  [...dates].sort((a, b) => (a === LAST ? 32 : a) - (b === LAST ? 32 : b));

/** The rule as the API takes it, on the days `startsOn` falls on where none is chosen. */
export function writeRule(rule: Rule, startsOn: string): string {
  const [, month = 1, date = 1] = startsOn.split("-").map(Number);
  const parts = [`FREQ=${FREQ[rule.unit]}`];
  if (rule.every > 1) parts.push(`INTERVAL=${String(rule.every)}`);
  if (rule.unit === "weeks" && rule.days.length)
    parts.push(`BYDAY=${rule.days.map((day) => DAYS[day]).join(",")}`);
  if (rule.day && (rule.unit === "months" || rule.unit === "years")) {
    // Without its months, a yearly rule would come in all of them
    if (rule.unit === "years")
      parts.push(`BYMONTH=${(rule.months.length ? rule.months : [month]).join(",")}`);
    if (rule.day.by === "weekday")
      parts.push(`BYDAY=${String(rule.day.nth)}${DAYS[rule.day.weekday] ?? ""}`);
    else
      parts.push(
        `BYMONTHDAY=${(rule.day.dates.length ? inOrder(rule.day.dates) : [date]).join(",")}`,
      );
  }
  if (rule.end.by === "date") parts.push(`UNTIL=${rule.end.on.replaceAll("-", "")}`);
  if (rule.end.by === "times") parts.push(`COUNT=${String(rule.end.times)}`);
  return parts.join(";");
}

/** Numbers of a list such as "1,15,-1", each allowed; null when one isn't. */
function numbers(text: string | undefined, allowed: (n: number) => boolean): number[] | null {
  const found = (text ?? "").split(",").map(Number);
  return found.every((n) => Number.isInteger(n) && allowed(n)) ? found : null;
}

/** The days of a month it says; undefined when the form has no such choice. */
function readDay(parts: Map<string, string>): MonthDay | null | undefined {
  const [byDay, byDate] = [parts.get("BYDAY"), parts.get("BYMONTHDAY")];
  if (byDay && byDate) return undefined;
  if (byDate) {
    const dates = numbers(byDate, (n) => n === LAST || (n >= 1 && n <= 31));
    return dates ? { by: "dates", dates: inOrder(dates) } : undefined;
  }
  if (!byDay) return null;
  const [, nth, day = ""] = /^\+?([1-4]|-1)([A-Z]{2})$/.exec(byDay) ?? [];
  const weekday = DAYS.indexOf(day);
  return weekday < 0 ? undefined : { by: "weekday", nth: Number(nth), weekday };
}

function readEnd(parts: Map<string, string>): End {
  const [until, count] = [parts.get("UNTIL"), parts.get("COUNT")];
  if (until) return { by: "date", on: until.replace(/^(\d{4})(\d{2})(\d{2})$/, "$1-$2-$3") };
  return count ? { by: "times", times: Number(count) } : { by: "never" };
}

/** The parts the form sets, by how often: a rule with another says more than the form can. */
const KNOWN: Record<Unit, string[]> = {
  days: [],
  weeks: ["BYDAY"],
  months: ["BYDAY", "BYMONTHDAY"],
  years: ["BYDAY", "BYMONTHDAY", "BYMONTH"],
};

/** What a rule says, or null when it says more than the form can. */
export function readRule(text: string): Rule | null {
  const parts = new Map(text.split(";").map((part) => part.split("=") as [string, string]));
  const unit = (Object.keys(FREQ) as Unit[]).find((u) => FREQ[u] === parts.get("FREQ"));
  if (!unit) return null;
  const known = ["FREQ", "INTERVAL", "COUNT", "UNTIL", ...KNOWN[unit]];
  if (![...parts.keys()].every((name) => known.includes(name))) return null;

  const rule: Rule = {
    every: Number(parts.get("INTERVAL") ?? 1),
    unit,
    days: [],
    months: [],
    day: null,
    end: readEnd(parts),
  };
  if (unit === "weeks" && parts.has("BYDAY")) {
    rule.days = (parts.get("BYDAY") ?? "").split(",").map((day) => DAYS.indexOf(day));
    rule.days.sort((a, b) => a - b);
    return rule.days.includes(-1) ? null : rule;
  }
  const day = unit === "weeks" ? null : readDay(parts);
  if (day === undefined) return null;
  // A yearly rule with only one of the two takes the other from RFC 5545: every month, or the day it starts on
  if (unit === "years" && (day !== null) !== parts.has("BYMONTH")) return null;
  const months = parts.has("BYMONTH")
    ? numbers(parts.get("BYMONTH"), (n) => n >= 1 && n <= 12)
    : [];
  if (!months) return null;
  return { ...rule, day, months: months.sort((a, b) => a - b) };
}

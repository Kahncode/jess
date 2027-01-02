// When a routine runs, as it is typed and as it is said: following your hours, or a time on days you set.

import type { Formatter } from "@/lib/format";
import { minutesOf } from "@/lib/hours";
import type { MadeRoutine, Schedule } from "./data";

export type Follows = Extract<Schedule, { kind: "follows_hours" }>["follows"];
type AtTime = Extract<Schedule, { kind: "at_time" }>;

export const FOLLOWS: Record<Follows, { pick: string; said: string }> = {
  first_window: { pick: "When my day starts", said: "When your first window of the day starts" },
  work_end: { pick: "When work ends", said: "When work ends, or your last window without work" },
  work_week_end: {
    pick: "Before my work week ends",
    said: "Two hours before your last work window of the week ends",
  },
  quarter_end: {
    pick: "As a quarter ends",
    said: "When work starts, on the first work day of each quarter's last week",
  },
};

export const EVERY_DAY = [0, 1, 2, 3, 4, 5, 6];
const WEEKDAYS = [0, 1, 2, 3, 4];

/**
 * Its days as chosen in the list: `all`, `weekdays`, one day (`day:5`), the first of one each month (`first:5`) or in
 * each quarter's last week (`quarter:0`), or several to press, each week (`days`) or the first of them each month
 * (`first`) or quarter (`quarter`).
 */
export interface TypedTime {
  every: string;
  /** Those pressed, for several. */
  days: number[];
  /** "10:00" */
  at: string;
}

const same = (a: readonly number[], b: readonly number[]) => a.join() === b.join();

export function typedOf({ at, days, monthly, quarterly }: AtTime): TypedTime {
  const sorted = [...days].sort((a, b) => a - b);
  const of = (every: string) => ({ every, days: sorted, at: at.slice(0, 5) });
  const rhythm = quarterly ? "quarter" : monthly ? "first" : null;
  if (sorted.length === 1) return of(`${rhythm ?? "day"}:${String(sorted[0])}`);
  if (rhythm) return of(rhythm);
  if (same(sorted, EVERY_DAY)) return of("all");
  return of(same(sorted, WEEKDAYS) ? "weekdays" : "days");
}

/** The days chosen; none while several are still to press. */
export function daysOf({ every, days }: TypedTime): number[] {
  if (every === "all") return EVERY_DAY;
  if (every === "weekdays") return WEEKDAYS;
  const one = every.split(":")[1];
  return one === undefined ? days : [Number(one)];
}

/** null while a day or the time is missing. */
export function scheduleOf(typed: TypedTime): AtTime | null {
  const days = daysOf(typed);
  if (!days.length || !typed.at) return null;
  const [rhythm] = typed.every.split(":");
  return {
    kind: "at_time",
    at: typed.at,
    days,
    monthly: rhythm === "first",
    quarterly: rhythm === "quarter",
  };
}

/** The choices of "Every", in the order the week is read. */
export function choices(days: readonly { day: number; label: string }[]) {
  return [
    { id: "all", label: "Day" },
    { id: "weekdays", label: "Weekday, Monday to Friday" },
    ...days.map(({ day, label }) => ({ id: `day:${String(day)}`, label })),
    { id: "days", label: "Several days" },
    ...days.map(({ day, label }) => ({
      id: `first:${String(day)}`,
      label: `First ${label} of the month`,
    })),
    { id: "first", label: "First of several days, each month" },
    ...days.map(({ day, label }) => ({
      id: `quarter:${String(day)}`,
      label: `${label} of a quarter's last week`,
    })),
    { id: "quarter", label: "First of several days, in a quarter's last week" },
  ];
}

/** In few words, on a button: "07:00", "Fri 16:00", "First Sat 10:00". Empty: your week has no time for it. */
export function shortWhen(
  format: Formatter,
  { schedule, usual_at: at }: Pick<MadeRoutine, "schedule" | "usual_at">,
): string {
  if (schedule.kind === "follows_hours") {
    if (!at) return "";
    if (schedule.follows === "quarter_end") return `${format.date(at)} ${format.time(at)}`;
    if (schedule.follows !== "work_week_end") return format.time(at);
    return `${format.weekdayName((new Date(at).getDay() + 6) % 7, "short")} ${format.time(at)}`;
  }
  if (schedule.kind === "when_happens") return "When something happens";
  const time = format.timeOfDay(minutesOf(schedule.at));
  const { every } = typedOf(schedule);
  if (every === "all") return time;
  if (every === "weekdays") return `Weekdays ${time}`;
  const names = daysOf(typedOf(schedule)).map((day) => format.weekdayName(day, "short"));
  const first = schedule.quarterly ? "Each quarter, " : schedule.monthly ? "First " : "";
  return `${first}${names.join(", ")} ${time}`;
}

/** Why it runs then: "When work ends: 18:00 next. Change your windows, and it moves along." */
export function followsWords(format: Formatter, routine: MadeRoutine): string {
  if (routine.schedule.kind !== "follows_hours") return "";
  const { said } = FOLLOWS[routine.schedule.follows];
  const at = routine.usual_at;
  if (routine.waits_for_goal)
    return `${said}. It waits until you have a goal for the year, so it doesn't run yet.`;
  if (!at) return `${said}. You have no window for that yet, so it doesn't run.`;
  const time = format.time(at);
  const { follows } = routine.schedule;
  const day = format.weekdayName((new Date(at).getDay() + 6) % 7, "long");
  const next =
    follows === "work_week_end"
      ? `${day}s ${time}`
      : `${follows === "quarter_end" ? `${format.date(at)} ` : ""}${time} next`;
  return `${said}: ${next}. Change your windows, and it moves along.`;
}

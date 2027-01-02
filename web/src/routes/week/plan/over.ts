// The days urgent work made longer than your limit (features §7, D205), in words: how long each is, and what for.

import type { Schemas } from "@/api/client";
import type { Formatter } from "@/lib/format";
import { dueDay, length } from "@/routes/projects/words";
import type { Rule } from "@/routes/rules/data";
import { paceRule } from "@/routes/rules/pace-rules";
import { listed } from "@/routes/projects/when/words";

type WentOver = Schemas["WentOver"];

export interface LongDay {
  day: string;
  /** All that is planned in it. Null: the limit it is over isn't the one of the whole day, in time. */
  minutes: number | null;
  /** Your limit of a whole day. */
  limit: number | null;
  because: WentOver[];
}

/** Each day once, in order. A day over several limits is as long as the one of the whole day says. */
export function longDays(
  over: readonly Schemas["DayOverLimit"][],
  rules: readonly Rule[],
): LongDay[] {
  const rule = paceRule(rules, "limit_day");
  const most = rule?.parameters.kind === "limit_day" ? (rule.parameters.minutes ?? null) : null;
  const days = new Map<string, LongDay>();
  for (const { day, rule_id: id, minutes, because } of over) {
    const known = days.get(day) ?? { day, minutes: null, limit: null, because: [] };
    const whole = id === rule?.id && most !== null && minutes !== null;
    const names = new Set(known.because.map((task) => task.item_id));
    days.set(day, {
      day,
      minutes: whole ? most + minutes : known.minutes,
      limit: whole ? most : known.limit,
      because: [...known.because, ...because.filter((task) => !names.has(task.item_id))],
    });
  }
  return [...days.values()].sort((a, b) => a.day.localeCompare(b.day));
}

/** In the day's head: "Overtime, 8 h 30". */
export const overtimeOf = ({ minutes }: LongDay) =>
  minutes === null ? "Overtime" : `Overtime, ${length(minutes)}`;

/** "Thursday is 8 h 30." */
export function longText(format: Formatter, { day, minutes }: LongDay): string {
  const name = format.weekday(format.moment(day, 12 * 60));
  return minutes === null ? `${name} goes over your limit.` : `${name} is ${length(minutes)}.`;
}

/** `"Contoso quote" is due Friday and takes 5 h 30`. */
function taskText(format: Formatter, { title, due, minutes }: WentOver, now: Date): string {
  const takes = minutes ? ` and takes ${length(minutes)}` : "";
  if (due === null) return `"${title}" can't wait${takes}`;
  const day = dueDay(format, due, now).replace(/^(To|Yester)/, (start) => start.toLowerCase());
  return `"${title}" ${due < format.dayKey(now) ? "was" : "is"} due ${day}${takes}`;
}

/** Why the day is long, then whether it is the only one: `alone`. */
export function reasonText(format: Formatter, long: LongDay, alone: boolean, now: Date): string {
  const why = listed(long.because.map((task) => taskText(format, task, now)));
  const rest =
    alone && long.limit !== null
      ? `The rest of the week stays within your ${length(long.limit)} a day.`
      : "";
  return [why && `${why}.`, rest].filter(Boolean).join(" ");
}

export const keepText = ({ limit }: LongDay) =>
  limit === null ? "Keep it to my limit" : `Keep it to ${length(limit)}`;

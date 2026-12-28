// The other side's opening hours as the form holds them: the same two times on some days, several times over when they
// differ, in their time zone.

import type { Schemas } from "@/api/client";
import type { Formatter } from "@/lib/format";
import { DAY_MINUTES } from "@/lib/hours";
import { daysText } from "@/routes/rules/words";
import { type Times, typedRange } from "@/routes/windows/typed";
import { hoursOf } from "@/routes/windows/week";
import { rangeText } from "@/routes/windows/words";

type Hours = Schemas["Hours"];

export interface OpenTimes {
  days: readonly number[];
  times: Times;
}

/** Hours to begin from, while there are none. */
export const USUAL: OpenTimes = {
  days: [0, 1, 2, 3, 4],
  times: { from: "09:00", to: "17:00" },
};

/** The hours of a week, the days with the same times together. */
export function openTimesOf({ weekly }: Hours): OpenTimes[] {
  const found = new Map<string, { days: number[]; times: Times }>();
  for (const { day, starts, ends } of weekly) {
    const times = { from: starts.slice(0, 5), to: ends.slice(0, 5) };
    const key = `${times.from} ${times.to}`;
    const same = found.get(key);
    if (same) same.days.push(day);
    else found.set(key, { days: [day], times });
  }
  return [...found.values()];
}

export const UNFINISHED =
  "Their hours need at least one day, and an end after their start. For a time past midnight, add other hours.";
export const OVERLAP = "Two of their hours are at the same time. Change one of them.";

/** The week they make, or what is wrong with them. */
export function weeklyOf(open: readonly OpenTimes[]): Hours["weekly"] | string {
  const weekly: { day: number; from: number; to: number }[] = [];
  for (const { days, times } of open) {
    const range = typedRange(times);
    if (!range || !days.length) return UNFINISHED;
    for (const day of days) {
      if (weekly.some((each) => each.day === day && each.from < range.to && range.from < each.to))
        return OVERLAP;
      weekly.push({ day, ...range });
    }
  }
  return weekly
    .sort((a, b) => a.day - b.day || a.from - b.from)
    .map(({ day, ...range }) => ({ day, ...hoursOf(range) }));
}

/** "Mon to Fri, 09:00 to 16:00"; null while its days or times are missing. */
export function openText(format: Formatter, { days, times }: OpenTimes): string | null {
  const range = typedRange(times);
  return range && days.length ? `${daysText(format, days)}, ${rangeText(format, range)}` : null;
}

const NEAR: Record<number, string> = { [-1]: ", from the day before", 1: ", from the next day" };

/** The same times on your clock, `ahead` minutes from theirs: "15:00 to 22:00 your time". */
export function yourTimes(format: Formatter, { times }: OpenTimes, ahead: number): string | null {
  const range = typedRange(times);
  if (!range) return null;
  const on = (minutes: number) => ((minutes % DAY_MINUTES) + DAY_MINUTES) % DAY_MINUTES;
  const [from, to] = [range.from + ahead, range.to + ahead];
  const day = NEAR[Math.floor(from / DAY_MINUTES)] ?? "";
  return `${rangeText(format, { from: on(from), to: on(to) })} your time${day}`;
}

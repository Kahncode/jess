// The dates of what is read aloud, in the formatter's locale and time zone: words, where a screen has figures.

import type { Formatter } from "@/lib/format";

/** A day as one says it: Today, Tomorrow, Thursday, Tuesday 22 December, 14 January 2027. */
export function sayDate(format: Formatter, at: Date | string, now: Date = new Date()): string {
  const [year, days] = [format.dayKey(at).slice(0, 4), format.day(at, now)];
  if (!/\d/.test(days)) return days;
  const end = year === format.dayKey(now).slice(0, 4) ? { weekday: "long" } : { year: "numeric" };
  const zone = format.timeZone && { timeZone: format.timeZone };
  const said = { day: "numeric", month: "long", ...end, ...zone } as Intl.DateTimeFormatOptions;
  return new Intl.DateTimeFormat(format.locale, said).format(new Date(at));
}

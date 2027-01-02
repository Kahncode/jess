// What a goal's chart is given: its readings, and round values and days along its axes.

import type { MeasureChartProps } from "@/components/measure-chart";
import type { Formatter } from "@/lib/format";
import type { Goal } from "./data";
import { measureText, standing, targetText, valueText } from "./words";

const DAY_MS = 24 * 60 * 60 * 1000;
// Under it, the days are written along the axis rather than the months
const IN_DAYS = 75;
const YEARLY = 12;

/** Three to five round values over what is shown, from 0 when it is near. */
export function roundValues(values: readonly number[]): number[] {
  const high = Math.max(...values, 0 - Infinity);
  const lowest = Math.min(...values);
  const low = lowest >= 0 && lowest < high * 0.6 ? 0 : lowest;
  const rough = (high - low || Math.abs(high) || 1) / 3;
  const ten = 10 ** Math.floor(Math.log10(rough));
  const step = ten * ([1, 2, 2.5, 5].find((each) => each * ten >= rough * 0.999) ?? 10);
  const first = Math.floor(low / step + 1e-9);
  const last = Math.ceil(high / step - 1e-9);
  return Array.from({ length: last - first + 1 }, (_, n) =>
    Number(((first + n) * step).toPrecision(12)),
  );
}

/** The first days of months over a period, or some of its days when it is short: `most` at most. */
function roundDays(format: Formatter, from: number, to: number, most: number) {
  const days = (to - from) / DAY_MS;
  if (days < IN_DAYS) {
    const step = Math.max(1, Math.ceil((days + 1) / most));
    return Array.from({ length: Math.floor(days / step) + 1 }, (_, n) => from + n * step * DAY_MS)
      .filter((at) => days < 1 || at <= to - (step * DAY_MS) / 2)
      .map((at) => ({ at, text: format.monthDay(new Date(at)) }));
  }
  const [year = 0, month = 1] = format.dayKey(new Date(from)).split("-").map(Number);
  const months = Array.from({ length: Math.ceil(days / 28) + 1 }, (_, n) =>
    Date.UTC(year, month - 1 + n, 1, 12),
  ).filter((at) => at >= from && at <= to - (to - from) * 0.05);
  const step = [1, 2, 3, 6, YEARLY].find((each) => months.length / each <= most);
  const every = step ?? YEARLY * Math.ceil(months.length / YEARLY / most);
  return months
    .filter((_, n) => n % every === 0)
    .map((at) => {
      const day = new Date(at).toISOString().slice(0, "2026-12-01".length);
      return { at, text: every < YEARLY ? format.shortMonth(day) : day.slice(0, 4) };
    });
}

/** Its chart; null while it has no reading. `narrow`: beside the list, or on a phone. */
export function chartOf(format: Formatter, goal: Goal, narrow: boolean): MeasureChartProps | null {
  const { measure, target, start, ends_on: end } = goal;
  const points = [...goal.readings].reverse().map(({ read_at: at, value }) => ({
    at: Date.parse(at),
    value,
    text: `${format.day(at)}: ${valueText(format, goal, value)}`,
  }));
  const last = points.at(-1);
  const first = points[0];
  if (!measure || !last || !first) return null;
  const noon = (day: string) => format.moment(day, 12 * 60).getTime();
  const ends = end ? noon(end) : null;
  const from = Math.min(first.at, noon(goal.starts_on));
  const to = Math.max(last.at, ends ?? 0, from + DAY_MS);
  const shown = [...points.map(({ value }) => value), target, ...(start === null ? [] : [start])];
  const [now, reach] = [valueText(format, goal, last.value), targetText(format, goal)];
  const { words } = standing(format, goal);
  return {
    label: `${measureText(measure)}: ${now} now, ${reach}. ${words}.`,
    points,
    target: { at: ends, value: target },
    now: `${now} now`,
    goal: reach,
    from,
    to,
    values: roundValues(shown).map((value) => ({ value, text: format.number(value, 6) })),
    days: roundDays(format, from, to, narrow ? 4 : 6),
    narrow,
  };
}

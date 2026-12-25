// What the forms of windows and rules read: the days of the week, days pressed, and two times as typed.

import { minutesOf, type Range } from "@/lib/hours";
import { useFormat } from "@/shell/format";

/** The days of the week in the order they are read, 0 being Monday. */
export function useDays(): { day: number; name: string; label: string }[] {
  const format = useFormat();
  const first = format.firstDayOfWeek() - 1;
  return [0, 1, 2, 3, 4, 5, 6].map((at) => {
    const day = (first + at) % 7;
    return {
      day,
      name: format.weekdayName(day, "short"),
      label: format.weekdayName(day, "long"),
    };
  });
}

/** The days, with this one pressed or not. */
export const pressed = (days: readonly number[], day: number) =>
  days.includes(day) ? days.filter((each) => each !== day) : [...days, day].sort((a, b) => a - b);

/** Two times as typed, "09:00". */
export interface Times {
  from: string;
  to: string;
}

/** The range typed; null while a time is missing, or it ends before it starts. */
export function typedRange({ from, to }: Times): Range | null {
  if (!from || !to) return null;
  const range = { from: minutesOf(from), to: minutesOf(to, true) };
  return range.from < range.to ? range : null;
}

export const BACKWARDS = "It ends before it starts. For a time past midnight, use two windows.";

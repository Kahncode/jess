// The times of day a schedule comes at, "HH:MM", in order: one by one, or every so many hours between two of them. Only
// the times are kept (D177): four or more the same whole hours apart are read, and said, as every so many hours.

import type { Formatter } from "@/lib/format";
import { minutesOf, timeText } from "@/lib/hours";
import { listed } from "./when/words";

export interface Hours {
  every: number;
  from: string;
  to: string;
}

/** Fewer are clearer one by one: "at 08:00, 14:00 and 20:00". */
const FEWEST = 4;

/** Every so many hours from one time to another, the last one included when it falls on it. */
export function everyHours({ every, from, to }: Hours): string[] {
  if (!from || !to || every < 1) return [];
  const times: string[] = [];
  for (let at = minutesOf(from); at <= minutesOf(to); at += every * 60) times.push(timeText(at));
  return times;
}

/** Times in order as every so many hours, or null when they aren't. */
export function readHours(times: readonly string[]): Hours | null {
  const [from, second] = times;
  const to = times.at(-1);
  if (times.length < FEWEST || !from || !second || !to) return null;
  const every = (minutesOf(second) - minutesOf(from)) / 60;
  if (!Number.isInteger(every)) return null;
  const hours = { every, from, to };
  return everyHours(hours).join() === times.join() ? hours : null;
}

/** "at 08:00 and 20:00", "every 3 hours from 09:00 to 18:00"; nothing without a time. */
export function timesWords(format: Formatter, times: readonly string[]): string {
  const say = (at: string) => format.time(`2000-01-01T${at}`);
  const short = times.map((at) => at.slice(0, 5));
  const hours = readHours(short);
  if (!hours) return short.length ? `at ${listed(short.map(say))}` : "";
  const every = hours.every === 1 ? "every hour" : `every ${String(hours.every)} hours`;
  return `${every} from ${say(hours.from)} to ${say(hours.to)}`;
}

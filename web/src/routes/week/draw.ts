// What the calendar component is given: the entries arranged on the days shown, with their words.

import type { AcrossEntry, TimedEntry, WeekEntry, WeekProps } from "@/components/week";
import type { Formatter } from "@/lib/format";
import { arrange, type Clash, type Entry } from "./arrange";
import { dayName, hoursOf, nameOf, readAt, whenOf } from "./words";

export interface Shown {
  entries: Entry[];
  /** The days drawn: seven, or one on a phone. */
  days: string[];
  clashes: Clash[];
  /** A calendar can't be read: what is planned from today on is unsure. */
  unsure: boolean;
}

/** What its look says, in words. */
function said(entry: Entry, clash: boolean, format: Formatter, now: Date): string[] {
  if (entry.kind === "jess")
    return ["planned", entry.block.done && "done", clash && "at the same time as an event"].filter(
      (word) => typeof word === "string",
    );
  const { calendar } = entry;
  const read = calendar?.last_read_at;
  return [
    calendar?.name ?? "",
    calendar?.problem && read ? `as last read at ${readAt(format, read, now)}` : "",
  ].filter(Boolean);
}

function drawn(entry: Entry, shown: Shown, format: Formatter, now: Date): WeekEntry {
  const clash = shown.clashes.some(({ block }) => block.id === entry.id);
  const words = [nameOf(entry), whenOf(entry, format), ...said(entry, clash, format, now)];
  return {
    id: entry.id,
    kind: entry.kind,
    name: nameOf(entry),
    time: hoursOf(entry, format),
    label: words.join(", "),
    ...(entry.kind === "jess"
      ? { done: entry.block.done, clash }
      : {
          calendar: entry.calendar?.color ?? undefined,
          stale: Boolean(entry.calendar?.problem),
        }),
  };
}

const isWeekend = (day: string) => [0, 6].includes(new Date(`${day}T00:00:00Z`).getUTCDay());

export function weekProps(
  shown: Shown,
  format: Formatter,
  now: Date,
): Omit<WeekProps, "open" | "onOpen"> {
  const { across, columns, start, end } = arrange(shown.entries, shown.days, format);
  const today = format.dayKey(now);
  return {
    start,
    end,
    hours: Array.from({ length: end - start - 1 }, (_, n) => ({
      at: start + n + 1,
      label: format.hour(start + n + 1),
    })),
    across: across.map(({ entry, ...place }): AcrossEntry => ({
      ...drawn(entry, shown, format, now),
      ...place,
    })),
    days: shown.days.map((day, n) => ({
      day,
      name: format.columnDay(day).name,
      label: dayName(format, day),
      today: day === today,
      weekend: isWeekend(day),
      now: day === today ? format.clock(now) : undefined,
      muted: shown.unsure && day >= today,
      entries: (columns[n] ?? []).map(({ entry, ...place }): TimedEntry => ({
        ...drawn(entry, shown, format, now),
        ...place,
      })),
    })),
  };
}

// Today's words (daily-1-today.js, HEADS): its title, which says what waits or how the day stands, and the line under it.

import type { Formatter } from "@/lib/format";
import type { Shown } from "@/routes/inbox/data";
import { spokenWhen } from "@/routes/inbox/time-words";
import { length } from "@/routes/projects/words";
import type { EventRow, Row } from "./arrange";

const NUMBERS = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine"];
const NOON = 12;

const inWords = (count: number) => NUMBERS[count] ?? String(count);

/** "Tuesday 15/12/26", for a day given as YYYY-MM-DD. */
export function dateLine(format: Formatter, day: string): string {
  const at = `${day}T12:00:00`;
  return `${format.weekday(at)} ${format.date(at)}`;
}

/** "Two answers before 18:00", when all are needed by one time still to come; "Two answers today" otherwise. */
export function answersLine(format: Formatter, cards: readonly Shown[], now: Date): string {
  const count = cards.length;
  const said = `${inWords(count)} ${count === 1 ? "answer" : "answers"}`;
  const by = new Set(cards.map(({ card }) => card.decide_by));
  const [at] = by;
  const together = by.size === 1 && at && Date.parse(at) > now.getTime();
  return together && format.day(at, now) === "Today"
    ? `${said} before ${format.time(at)}`
    : `${said} today`;
}

/** "Lunch lasts until 13:30.", "Party lasts until tomorrow 02:00.": the last to end of the events under way. */
function underWay(format: Formatter, events: readonly EventRow[], now: Date): string | undefined {
  let last: { name: string; ends: string } | undefined;
  for (const { name, ends } of events) {
    if (!ends || Date.parse(ends) <= now.getTime()) continue;
    if (!last || Date.parse(ends) > Date.parse(last.ends)) last = { name, ends };
  }
  if (!last) return undefined;
  // One that ends at midnight isn't on the next day
  const sameDay = format.dayKey(new Date(Date.parse(last.ends) - 1)) === format.dayKey(now);
  return `${last.name} lasts until ${sameDay ? format.time(last.ends) : spokenWhen(format, last.ends)}.`;
}

/** What is left of a day whose tasks are done: what comes next, what is under way, or "Your evening is free.". */
function restLine(format: Formatter, rows: readonly Row[], unread: boolean, now: Date) {
  const events = rows.filter((row) => row.kind === "event");
  const next = events.find((row) => row.starts && Date.parse(row.starts) > now.getTime());
  if (next) return `${next.name} is still to come, at ${next.time}.`;
  const current = underWay(format, events, now);
  if (current) return current;
  // A calendar that can't be read may hold something
  if (unread) return undefined;
  return format.clock(now) < NOON ? "The rest of your day is free." : "Your evening is free.";
}

export interface Standing {
  /** The day where you are, YYYY-MM-DD. */
  today: string;
  now: Date;
  /** The cards to answer today. */
  waiting: readonly Shown[];
  /** Whether others can wait. */
  later: boolean;
  /** The day's rows; null until it is read, or when only an old copy is there. */
  rows: readonly Row[] | null;
  spare: number | null;
  finished: boolean;
  unread: boolean;
}

export interface Head {
  title: string;
  /** Shorter on a phone, where the title says it. */
  phoneTitle?: string | undefined;
  note?: string | undefined;
  phoneNote?: string | undefined;
}

export function headOf(format: Formatter, standing: Standing): Head {
  const { today, now, waiting, later, rows, spare, finished, unread } = standing;
  const date = dateLine(format, today);
  const answers = waiting.length ? answersLine(format, waiting, now) : undefined;
  if (!rows) return answers ? { title: answers, note: date, phoneNote: date } : { title: date };
  if (finished && !answers) return { title: date, note: restLine(format, rows, unread, now) };
  const planned = rows.length > 0;
  const left = spare ? length(spare) : undefined;
  if (answers) {
    const plan = left ? `Your day is planned, with ${left} to spare.` : "Your day is planned.";
    const note = finished || !planned ? date : `${date}. ${plan}`;
    return { title: answers, note, phoneNote: date };
  }
  const note = left && planned ? `${date}. You have ${left} to spare.` : date;
  if (!planned) return { title: "Nothing planned today", note, phoneNote: date };
  return {
    title: "Your day is planned",
    phoneTitle: later ? undefined : "Nothing needs you",
    note,
    phoneNote: date,
  };
}

/** "Two done, three slipped"; undefined for a day with neither. */
export function wrapTitle({ done, slipped }: { done: number; slipped: number }) {
  const both = [done && `${inWords(done)} done`, slipped && `${inWords(slipped)} slipped`]
    .filter(Boolean)
    .join(", ");
  return both ? both.charAt(0) + both.slice(1).toLowerCase() : undefined;
}

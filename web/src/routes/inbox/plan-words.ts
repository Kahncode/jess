// The words of the cards about the plan (daily-1-planning.js; voice: Questions), beside what the card itself says: a
// task that doesn't fit before its due date, and times that would have to move.

import type { Formatter } from "@/lib/format";
import type { Card } from "@/routes/inbox/data";
import { type BesideOf, besideOf, spokenWhen } from "@/routes/inbox/time-words";
import type { CanHappen } from "@/routes/projects/when/data";
import { canHappenFact, listed } from "@/routes/projects/when/words";
import { length } from "@/routes/projects/words";

type NoFit = BesideOf<"no_fit">;

/** At noon of a date with no time, so that it is the same day in every zone near yours. */
const noon = (day: string) => `${day}T12:00:00`;

/** "Thu 10:30" within the week, "Tue 22/12 10:30" after. */
export function shortWhen(format: Formatter, at: string): string {
  const day = format.day(at);
  const near = day === "Tomorrow" || day === format.weekday(at);
  return near
    ? `${format.shortDay(at).split(/[ ,]/)[0] ?? ""} ${format.time(at)}`
    : format.when(at);
}

/** The line under its title in the list. */
export function planGist(card: Card, format: Formatter): string | undefined {
  const beside = besideOf(card, "no_fit");
  if (!beside) return undefined;
  if (beside.outside.length)
    return `Fits only outside ${listed(beside.outside.map((name) => name.toLowerCase()))}`;
  if (beside.exception_at) return `Fits only ${spokenWhen(format, beside.exception_at)}`;
  return "No time left";
}

/** The hours it is planned in, by their names when you chose them: "Work hours". */
export function hoursFact(format: Formatter, found: CanHappen): string {
  const names = found.windows.windows.map(({ name }) => name);
  return found.windows.said_by && !found.unmet && names.length
    ? names.join(", ")
    : canHappenFact(format, found, false);
}

const dayName = (format: Formatter, day: string) => {
  const said = format.day(noon(day));
  return said === "Today" || said === "Tomorrow" ? said.toLowerCase() : said;
};

/** "Thursday has 40 min left after "Write the quote", Saturday is full, and you are off on Friday." */
export function whyFull(format: Formatter, { days, after }: NoFit): string {
  const last = after.at(-1);
  const at = last?.starts_at ?? null;
  const parts = days.map(({ day, free_minutes: free, away }) => {
    const name = dayName(format, day);
    const relative = name === "today" || name === "tomorrow";
    if (away && !free) return { away: true, text: relative ? name : `on ${name}` };
    if (!free) return { away: false, text: `${name} is full` };
    const comes = at && format.day(at) === format.day(noon(day));
    const then = comes && last ? ` after "${last.title}"` : "";
    return { away: false, text: `${name} has ${length(free)} left${then}` };
  });
  const off = parts.filter((part) => part.away).map(({ text }) => text);
  const said = parts.filter((part) => !part.away).map(({ text }) => text);
  const all = off.length ? [...said, `you are off ${listed(off)}`] : said;
  const text =
    all.length > 1 ? `${all.slice(0, -1).join(", ")}, and ${all.at(-1) ?? ""}` : all.join("");
  return text && `${text.charAt(0).toUpperCase()}${text.slice(1)}.`;
}

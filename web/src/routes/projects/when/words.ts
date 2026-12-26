// When something can happen, in words (plan-item-1-when.js): "Weekdays, 09:00 to 16:00", "Tue to Thu, in Work", or the
// sides that don't meet.

import { ApiError, type Schemas } from "@/api/client";
import type { Formatter } from "@/lib/format";
import { DAY_MINUTES, type Range } from "@/lib/hours";
import { capital, daysText, MODES } from "@/routes/rules/words";
import { rangeOf } from "@/routes/windows/week";
import { rangeText } from "@/routes/windows/words";
import type { CanHappen } from "./data";

type Side = Schemas["Side"];

/** "a", "a and b", "a, b and c". */
export function listed(words: readonly string[]): string {
  const last = words.at(-1) ?? "";
  return words.length > 1 ? `${words.slice(0, -1).join(", ")} and ${last}` : last;
}

const WEEKDAYS = "0,1,2,3,4";
const WEEKEND = "5,6";

function onDays(format: Formatter, days: readonly number[]): string {
  const key = days.join(",");
  if (key === WEEKDAYS) return "weekdays";
  return key === WEEKEND ? "weekends" : daysText(format, days);
}

const hoursText = (format: Formatter, range: Range) =>
  range.from === 0 && range.to === DAY_MINUTES ? "all day" : rangeText(format, range);

/** The usual week: "weekdays, 09:00 to 11:00 and 14:00 to 16:00; Sat, 10:00 to 12:00". */
function usualText(format: Formatter, found: CanHappen): string {
  const byDays = new Map<string, string[]>();
  for (const { days, ...hours } of found.usual) {
    const on = onDays(format, days);
    byDays.set(on, [...(byDays.get(on) ?? []), hoursText(format, rangeOf(hours))]);
  }
  const usual = [...byDays].map(([on, hours]) => `${on}, ${listed(hours)}`).join("; ");
  const [first] = found.ranges;
  if (usual || !first) return usual;
  // Only on a date with hours of its own
  return `${format.when(first.starts_at)} to ${format.time(first.ends_at)}`;
}

/** A project's: its days and the names of its hours, which its tasks follow. */
function namedText(format: Formatter, { days, windows }: CanHappen): string {
  const on = days ? [daysText(format, days.days)] : [];
  if (!windows.said_by) return on.length ? on.join() : "in any of your hours";
  return [...on, `in ${windows.windows.map(({ name }) => name).join(", ")}`].join(", ");
}

const peopleText = (found: CanHappen) => listed(found.unmet?.people.map(({ name }) => name) ?? []);

function sideText(format: Formatter, found: CanHappen, side: Side): string {
  const calls = found.theirs.find(({ mode }) => mode)?.mode;
  switch (side) {
    case "windows": {
      const names = found.windows.windows.map(({ name }) => name);
      return found.windows.said_by ? `your hours in ${listed(names)}` : "your hours";
    }
    case "days":
      return `the days you chose (${daysText(format, found.days?.days ?? [])})`;
    case "place":
      return "the opening hours of the place";
    case "item":
      return "their opening hours";
    case "person":
      return `when ${peopleText(found)} can be reached`;
    case "mode":
      return `the opening hours for ${calls ? MODES[calls].toLowerCase() : "this kind of work"}`;
  }
}

/** Why it can't happen: "your hours in Work and their opening hours don't meet". Null when it can. */
export function unmetText(format: Formatter, found: CanHappen): string | null {
  if (!found.unmet) return null;
  const { one, other } = found.unmet;
  // Its people are one side in words, however many there are
  const unmet = [...new Set([...one, other])];
  if (unmet.join() === "person")
    return one.length
      ? `${peopleText(found)} can never be reached at the same time`
      : `${peopleText(found)} can't be reached in the next four weeks`;
  const sides = unmet.map((side) => sideText(format, found, side));
  if (!one.length) return `there is no time in ${listed(sides)} in the next four weeks`;
  return `${listed(sides)} ${one.length > 1 ? "never all meet" : "don't meet"}`;
}

/** When it can happen, inside a sentence. */
export function canHappenText(format: Formatter, found: CanHappen, project: boolean): string {
  return project ? namedText(format, found) : usualText(format, found);
}

/** The line among its facts. */
export function canHappenFact(format: Formatter, found: CanHappen, project: boolean): string {
  const unmet = unmetText(format, found);
  return unmet ? `Not possible: ${unmet}` : capital(canHappenText(format, found, project));
}

/** Why there is no answer. */
export const unknownText = (error: unknown) =>
  error instanceof ApiError && error.code === "no_time_zone"
    ? "I can't tell without your time zone: set it in Settings, You"
    : "I can't tell right now";

/** Who says what it inherits: "your Personal space", a project's name; null when nothing does. */
export function saidBy(scope: Schemas["ScopeView"] | null | undefined): string | null {
  if (!scope) return null;
  if (scope.space_id) return `your ${scope.name ?? ""} space`;
  if (scope.item_id) return scope.name ?? "";
  return scope.mode
    ? `your rule for ${MODES[scope.mode].toLowerCase()}`
    : "your rule for everything";
}

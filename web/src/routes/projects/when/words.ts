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
type Unmet = Schemas["Unmet"];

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

/** How each side is called, unless whoever asks knows more of it. */
const SIDES: Record<Exclude<Side, "person">, string> = {
  windows: "your hours",
  days: "the days you chose",
  place: "the opening hours of the place",
  item: "their opening hours",
  mode: "the opening hours for this kind of work",
};

/** Only its people don't meet: no hours of yours, or of a place, are in the way. */
const onlyPeople = ({ one, other }: Unmet) =>
  other === "person" && one.length > 0 && one.every((side) => side === "person");

/** The sides that don't meet: "Marta and Tom have no time in common". `within`: the time looked at. */
export function unmetWords(
  unmet: Unmet,
  within: string,
  known: Partial<Record<Side, string>> = {},
): string {
  const names = listed(unmet.people.map(({ name }) => name));
  if (onlyPeople(unmet)) return `${names} have no time in common`;
  const { one, other } = unmet;
  if (!one.length && other === "person") return `${names} can't be reached ${within}`;
  // Its people are one side in words, however many there are
  const sides = [...new Set([...one, other])].map((side) =>
    side === "person" ? `when ${names} can be reached` : (known[side] ?? SIDES[side]),
  );
  if (!one.length) return `there is no time in ${listed(sides)} ${within}`;
  return `${listed(sides)} ${one.length > 1 ? "never all meet" : "don't meet"}`;
}

/** Why it can't happen: "your hours in Work and their opening hours don't meet". Null when it can. */
export function unmetText(format: Formatter, found: CanHappen): string | null {
  if (!found.unmet) return null;
  const names = found.windows.windows.map(({ name }) => name);
  const mode = found.theirs.find((each) => each.mode)?.mode;
  return unmetWords(found.unmet, "in the next four weeks", {
    ...(found.windows.said_by && { windows: `your hours in ${listed(names)}` }),
    days: `the days you chose (${daysText(format, found.days?.days ?? [])})`,
    ...(mode && { mode: `the opening hours for ${MODES[mode].toLowerCase()}` }),
  });
}

/** When it can happen, inside a sentence. */
export function canHappenText(format: Formatter, found: CanHappen, project: boolean): string {
  return project ? namedText(format, found) : usualText(format, found);
}

/** The line among its facts. */
export function canHappenFact(format: Formatter, found: CanHappen, project: boolean): string {
  // The card on its page says who
  if (found.unmet && onlyPeople(found.unmet)) return "Never: no time in common";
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

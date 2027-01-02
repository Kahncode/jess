// What a goal's number says (voice.md): "€900 of €6,000", "Behind: €900, and €1,500 by now", "10 km by 30/06/27".

import type { Status as DotStatus } from "@/components/surfaces";
import type { Formatter } from "@/lib/format";
import type { GoalNumber, Measure } from "./data";

const CURRENCIES: Record<string, string> = {
  "€": "EUR",
  eur: "EUR",
  euro: "EUR",
  euros: "EUR",
  $: "USD",
  usd: "USD",
  "£": "GBP",
  gbp: "GBP",
  chf: "CHF",
};
const MOST_DIGITS = 6;

const rounded = (value: number, digits: number) => Number(value.toFixed(digits));

/** A value of the goal's number, in its unit: "6.5 km", "€900", "33%" of the work. */
export function valueText(
  format: Formatter,
  { measure }: Pick<GoalNumber, "measure">,
  value: number,
  digits = measure ? MOST_DIGITS : 0,
): string {
  const shown = rounded(value, digits);
  if (!measure) return `${format.number(shown, digits)}%`;
  const currency = CURRENCIES[measure.unit?.toLowerCase() ?? ""];
  if (currency) return format.amount(shown, currency);
  const number = format.number(shown, digits);
  return measure.unit ? `${number} ${measure.unit}` : number;
}

/** Where a straight line has it today, as finely as it takes to differ from where it is. */
export function shouldBeText(format: Formatter, goal: GoalNumber): string | null {
  const { value, start, target, should_be: should } = goal;
  if (should === null) return null;
  const span = Math.abs(target - (start ?? 0));
  let digits = span >= 50 ? 0 : span >= 5 ? 1 : 2;
  const at = value === null || value === should ? null : valueText(format, goal, value);
  while (digits < MOST_DIGITS && valueText(format, goal, should, digits) === at) digits += 1;
  return valueText(format, goal, should, digits);
}

/** The part of the way from its start to its target, 0 to 1; null while there is no number. */
export function shareOf({ value, start, target }: GoalNumber): number | null {
  if (value === null || start === null) return null;
  if (start === target) return 1;
  return Math.min(1, Math.max(0, (value - start) / (target - start)));
}

/** How it goes, with its dot. */
export function standing(format: Formatter, goal: GoalNumber): { dot: DotStatus; words: string } {
  const { value } = goal;
  if (value === null) return { dot: "idle", words: "No number yet" };
  const at = valueText(format, goal, value);
  switch (goal.going) {
    case "reached":
      return { dot: "done", words: "Reached" };
    case "on_track":
      return { dot: "done", words: "On track" };
    case "behind":
      return {
        dot: "soon",
        words: `Behind: ${at}, and ${shouldBeText(format, goal) ?? ""} by now`,
      };
    case "unknown":
      return { dot: "idle", words: `At ${at}, with no date to reach it by` };
  }
}

const dayText = (format: Formatter, day: string) => format.date(`${day}T12:00:00`);

/** "10 km by 30/06/27". */
export function targetText(format: Formatter, goal: GoalNumber): string {
  const target = valueText(format, goal, goal.target);
  return goal.ends_on ? `${target} by ${dayText(format, goal.ends_on)}` : target;
}

/** Its number against its target. */
export function againstTarget(format: Formatter, goal: GoalNumber): string | null {
  const { value, start, target } = goal;
  if (value === null) return null;
  const [at, to] = [valueText(format, goal, value), valueText(format, goal, target)];
  if (!goal.measure) return `${at} of the work done`;
  return start ? `${at}, from ${valueText(format, goal, start)} to ${to}` : `${at} of ${to}`;
}

/** Where a straight line to its date has it today. */
export function paceText(format: Formatter, goal: GoalNumber): string | null {
  const should = shouldBeText(format, goal);
  if (should === null || goal.ends_on === null || goal.going === "reached") return null;
  return `On pace for ${dayText(format, goal.ends_on)} would be ${should} by now.`;
}

export const ASKED = [
  { id: "weekly", label: "Each week" },
  { id: "monthly", label: "Each month" },
  { id: "quarterly", label: "Every three months" },
  { id: "yearly", label: "Each year" },
] as const;

const HOUR = 60;
const DAY = 24 * HOUR;
/** How often a script looks, in minutes. */
export const LOOKS = [
  { id: HOUR, label: "Each hour" },
  { id: DAY, label: "Each day" },
  { id: 7 * DAY, label: "Each week" },
] as const;

/** "Each day", "Every 3 hours". */
export function looksText(minutes: number): string {
  const usual = LOOKS.find(({ id }) => id === minutes);
  if (usual) return usual.label;
  return minutes % HOUR
    ? `Every ${String(minutes)} minutes`
    : `Every ${String(minutes / HOUR)} hours`;
}

const inSentence = (text: string) => text.charAt(0).toLowerCase() + text.slice(1);

/** How the number is known: "I ask you each week". */
export function howText(measure: Measure | null): string {
  if (!measure) return "I count the work done on its tasks";
  if (measure.method === "derived") return "I count the tasks you finish";
  if (measure.method === "asked") {
    const often = ASKED.find(({ id }) => id === measure.asked_every)?.label ?? "";
    return `I ask you ${inSentence(often)}`;
  }
  const from = measure.page ? (URL.parse(measure.page)?.host ?? measure.page) : "a connected app";
  return `I read it from ${from} ${inSentence(looksText(measure.every_min ?? DAY))}`;
}

/** "Longest run, in km". */
export const measureText = ({ name, unit }: Pick<Measure, "name" | "unit">) =>
  unit ? `${name}, in ${unit}` : name;

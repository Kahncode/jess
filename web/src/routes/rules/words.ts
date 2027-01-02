// What a rule says, in words (setup-rules.js): "Contoso, only on" and "Tue to Thu".

import type { Schemas } from "@/api/client";
import { minutesOf } from "@/lib/hours";
import type { Formatter } from "@/lib/format";
import { length, plural } from "@/routes/projects/words";
import type { Window } from "@/routes/windows/data";
import { rangeText } from "@/routes/windows/words";
import type { Rule, Strength } from "./data";

export const STRENGTHS: { id: Strength; label: string }[] = [
  { id: "always", label: "Always" },
  { id: "ask_first", label: "Ask me first" },
  { id: "when_possible", label: "When possible" },
];

export const MODES: Record<Schemas["Mode"], string> = {
  deep: "Deep work",
  quick: "Quick tasks",
  call: "Calls",
  email: "Email",
  errand: "Errands",
  admin: "Admin",
  social: "Social",
};

export interface Words {
  /** What it says, after what it applies to: "only on". */
  says: string;
  value: string;
  note?: string | undefined;
}

/** "Tue to Thu", "Mon, Wed", "every day". */
export function daysText(format: Formatter, days: readonly number[]): string {
  if (days.length === 7) return "every day";
  const runs: number[][] = [];
  for (const day of [...days].sort((a, b) => a - b)) {
    const run = runs.at(-1);
    if (run?.at(-1) === day - 1) run.push(day);
    else runs.push([day]);
  }
  const name = (day: number | undefined) => format.weekdayName(day ?? 0, "short");
  return runs
    .flatMap((run) =>
      run.length > 2 ? [`${name(run[0])} to ${name(run.at(-1))}`] : run.map((day) => name(day)),
    )
    .join(", ");
}

const between = (format: Formatter, { starts, ends }: { starts: string; ends: string }) =>
  rangeText(format, { from: minutesOf(starts), to: minutesOf(ends, true) });

const most = ({ minutes, tasks }: { minutes?: number | null; tasks?: number | null }) =>
  minutes ? length(minutes) : plural(tasks ?? 0, "task");

/** "Thu, only the week of 28/12/2026"; nothing when it always holds. */
function whenText(
  format: Formatter,
  { days, week }: { days?: readonly number[] | null; week?: string | null },
): string | undefined {
  const said = [
    days ? daysText(format, days) : "",
    week ? `only the week of ${format.date(`${week}T12:00:00`)}` : "",
  ];
  return said.filter(Boolean).join(", ") || undefined;
}

/** Two hours of work and their breaks: "1 h 50, then 10 min". */
function breakNote(each: number): string | undefined {
  if (each >= 30) return undefined;
  return `Taken together: ${length(120 - 2 * each)}, then ${length(2 * each)}`;
}

/** `whole`: it applies to everything. */
export function wordsOf(
  format: Formatter,
  parameters: Rule["parameters"],
  windows: readonly Window[],
  whole: boolean,
): Words {
  switch (parameters.kind) {
    case "hours": {
      const names = windows
        .filter(({ id }) => parameters.windows.includes(id))
        .map(({ name }) => name);
      const days = parameters.days ? [daysText(format, parameters.days)] : [];
      return {
        says: parameters.windows.length ? "only in" : "only on",
        value: [...names, ...days].join(", "),
      };
    }
    case "gap":
      return {
        says: whole ? "gap after a meeting" : "gap after each task",
        value: length(parameters.minutes),
      };
    case "no_go":
    case "preferred": {
      const never = whole ? "nothing planned" : "never planned";
      return {
        says: parameters.kind === "no_go" ? never : "rather",
        value: between(format, parameters),
        note: parameters.days ? daysText(format, parameters.days) : undefined,
      };
    }
    case "limit_day": {
      const { starts, ends } = parameters;
      return {
        says:
          starts && ends ? `${between(format, { starts, ends })}, at most` : "in a day, at most",
        value: most(parameters),
        note: whenText(format, parameters),
      };
    }
    case "limit_week":
      return { says: "at most", value: `${length(parameters.minutes)} a week` };
    case "longest_task":
      return { says: "longest task in one go", value: length(parameters.minutes) };
    case "longest_without_break":
      return {
        says: "longest time without a break",
        value: length(parameters.minutes),
        note: `Then at least ${length(parameters.break_minutes)}`,
      };
    case "break_per_hour":
      return {
        says: "break for each hour of work",
        value: length(parameters.break_minutes),
        note: breakNote(parameters.break_minutes),
      };
    case "own_words":
      return { says: "in your words", value: parameters.words };
  }
}

export const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

/** What it applies to: a space, an item or a kind of work; null for everything. */
export function subjectOf({ applies_to: scope }: Pick<Rule, "applies_to">): string | null {
  return scope.mode ? MODES[scope.mode] : (scope.name ?? null);
}

/** On the page of what it applies to, as a fact: "At most", "16 h a week". */
export function ruleFact(
  format: Formatter,
  parameters: Rule["parameters"],
  windows: readonly Window[],
): [string, string] {
  const { says, value, note } = wordsOf(format, parameters, windows, false);
  return [capital(says), [value, note].filter(Boolean).join(", ")];
}

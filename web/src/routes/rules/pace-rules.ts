// The three rules of how full a day gets (D85), found among yours: Settings shows them apart from the others.

import type { Kind, Rule } from "./data";

export interface Pace {
  kind: Kind;
  name: string;
  note?: string;
}

export const PACE: Pace[] = [
  {
    kind: "limit_day",
    name: "Planned in a day, at most",
    note: "Tasks, the breaks between them and meetings",
  },
  { kind: "longest_without_break", name: "Longest time without a break" },
  { kind: "break_per_hour", name: "Break for each hour of work" },
];

/** The rule on everything a line of `PACE` shows: for a day, the one on every whole day. */
export function paceRule(rules: readonly Rule[], kind: Kind): Rule | undefined {
  return rules.find(({ parameters, applies_to: scope }) => {
    if (parameters.kind !== kind || scope.space_id || scope.item_id || scope.mode) return false;
    if (parameters.kind !== "limit_day") return true;
    const { minutes, starts, days, week } = parameters;
    return Boolean(minutes && !starts && !days && !week);
  });
}

export function isPace(rules: readonly Rule[], rule: Rule): boolean {
  return PACE.some(({ kind }) => paceRule(rules, kind)?.id === rule.id);
}

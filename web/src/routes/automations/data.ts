// Automations' data (features §9, jess-automations.js): everything Jess does by itself, each in one group, in the
// groups' order, then by next time, as the API sorts them. The filters by space and kind, and what a row says.

import { api, dataOf, type Schemas } from "@/api/client";
import type { IconName } from "@/components/actions";
import { liveQuery } from "@/shell/live";

export type Automation = Schemas["AutomationView"];
export type Kind = Automation["kind"];
export type Group = Automation["group"];
export type Run = Schemas["RunView"];
export type Repair = Schemas["RepairView"];

// A pause, a skip or a move is a command (change_sets); a run, its result the next time and a repair are the worker's
export const automationsQuery = liveQuery({
  queryKey: ["automations"],
  queryFn: async () => dataOf(await api.GET("/api/automations")),
  tables: ["change_sets", "runs", "wakes", "cost_entries", "script_repairs"],
});

export const GROUPS: Record<Group, string> = {
  running_now: "Running now",
  failed: "Failed",
  today: "Today",
  later: "Later",
  when_something_happens: "When something happens",
  not_on_yet: "Not on yet",
  paused: "Paused",
};

export const KINDS: Record<Kind, { label: string; filter: string; icon: IconName }> = {
  routine: { label: "Routine", filter: "Routines", icon: "repeat" },
  condition: { label: "Condition", filter: "Conditions", icon: "eye" },
  follow_up: { label: "Follow-up", filter: "Follow-ups", icon: "clock" },
  reminder: { label: "Reminder", filter: "Reminders", icon: "bell" },
};

/** One automation's id in the address: a routine by its name, a condition or a reminder by theirs. */
export function idOf(automation: Automation): string {
  if (automation.routine) return `routine:${automation.routine}`;
  if (automation.condition_id) return `condition:${automation.condition_id}`;
  if (automation.follow_id) return `follow:${automation.follow_id}`;
  return `reminder:${automation.reminder_id ?? automation.name}`;
}

/** The id in the address of a routine being added, which no automation has. */
export const NEW_ROUTINE = "new";

/** Those made of parts, which have a page of their own (jess/commands/routines/rows.py). */
export const isMade = ({ routine }: Automation) => routine?.startsWith("routines.r") ?? false;

/** The script Jess is mending in it, or couldn't mend and asks about. */
export const troubleOf = ({ repairs }: Automation): Repair | null =>
  repairs.find(({ state, decision_id }) => state === "mending" || decision_id !== null) ?? null;

export interface Filters {
  /** The space chosen on this device, or null for all. */
  space: string | null;
  /** null: any kind. */
  kind: Kind | null;
}

/** Those the filters keep: a routine for every space is in each of them. */
export function filtered(automations: readonly Automation[], { space, kind }: Filters) {
  return automations.filter(
    (automation) =>
      (kind === null || automation.kind === kind) &&
      (space === null || automation.space_id === null || automation.space_id === space),
  );
}

/** The automations by group, in the groups' order, leaving out the empty ones. */
export function byGroup(automations: readonly Automation[]) {
  return (Object.keys(GROUPS) as Group[])
    .map((group) => ({
      group,
      label: GROUPS[group],
      automations: automations.filter((automation) => automation.group === group),
    }))
    .filter((group) => group.automations.length > 0);
}

/** The line under the title: "2 running, 14 waiting, 1 failed." */
export function counts(automations: readonly Automation[]): string {
  const count = (groups: Group[]) => automations.filter((a) => groups.includes(a.group)).length;
  const parts: [number, string][] = [
    [count(["running_now"]), "running"],
    [count(["today", "later", "when_something_happens", "not_on_yet"]), "waiting"],
    [count(["failed"]), "failed"],
  ];
  const said = parts.filter(([n]) => n > 0).map(([n, words]) => `${String(n)} ${words}`);
  return said.length ? `${said.join(", ")}.` : "Nothing yet.";
}

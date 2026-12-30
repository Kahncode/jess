// Activity's data (features §9, tech §2.7): change sets newest first from `GET /api/activity`, grouped by day, each
// with what it touched and whether it can still be undone.

import { infiniteQueryOptions } from "@tanstack/react-query";

import { api, dataOf, type Schemas } from "@/api/client";
import type { Formatter } from "@/lib/format";

export type Entry = Schemas["EntryOut"];
export type Who = "jess" | "you" | "agents";

export interface Filters {
  who: Who;
  /** The key of the one of your other agents whose entries are shown; null for all. */
  agent: string | null;
  /** The space chosen on this device; null for all. */
  space: string | null;
  failed: boolean;
  search: string;
}

// What Jess did includes what the system did for it, such as noting the device's time zone
const ACTORS: Record<Who, Schemas["Actor"][]> = {
  jess: ["jess", "system"],
  you: ["you"],
  agents: ["agent"],
};

export function activityQuery(filters: Filters) {
  return infiniteQueryOptions({
    queryKey: ["activity", filters],
    queryFn: async ({ pageParam }) =>
      dataOf(
        await api.GET("/api/activity", {
          params: {
            query: {
              actor: ACTORS[filters.who],
              agent_key_id: filters.agent,
              space_id: filters.space,
              failed: filters.failed || null,
              q: filters.search || null,
              before: pageParam,
            },
          },
        }),
      ),
    initialPageParam: null as string | null,
    getNextPageParam: (page) => page.next_before,
    // Every change is a change set: any of them may add an entry or change whether one can be undone
    meta: { tables: ["change_sets"] },
  });
}

export interface Day {
  label: string;
  entries: Entry[];
}

/** The entries by day, newest first: Today, Yesterday, then the date. */
export function byDay(entries: readonly Entry[], format: Formatter, now: Date): Day[] {
  const days = new Map<string, Day>();
  for (const entry of entries) {
    const key = format.dayKey(entry.created_at);
    const day = days.get(key) ?? { label: format.day(entry.created_at, now), entries: [] };
    day.entries.push(entry);
    days.set(key, day);
  }
  return [...days.values()];
}

// What an entry touched is shown for the rows a person knows by a name; the rest is how Jess keeps them
const NOUNS: Record<string, string> = {
  items: "A task",
  spaces: "A space",
  labels: "A label",
  measures: "A measure",
  settings: "Your settings",
  shortcuts: "A shortcut",
};
const DONE: Record<Schemas["ChangeOut"]["kind"], string> = {
  added: "Added",
  changed: "Changed",
  removed: "Removed",
};
const SINCE: Record<Schemas["ChangedSinceOut"]["state"], string> = {
  changed: "Changed since",
  removed: "Removed since",
  added: "Back since",
};

export interface Touched {
  key: string;
  name: string;
  note: string;
}

/** Each row the entry touched, by name, with what it did to it, or what happened to it since. */
export function touched(entry: Entry): Touched[] {
  return entry.changes.flatMap((change) => {
    const noun = NOUNS[change.table];
    if (noun === undefined) return [];
    const since = entry.changed_since.find(
      (c) => c.table === change.table && c.row_id === change.row_id,
    );
    return [
      {
        key: `${change.table}:${change.row_id}`,
        name: change.name ?? noun,
        note: since ? SINCE[since.state] : DONE[change.kind],
      },
    ];
  });
}

/** Why an entry changed since can't be undone, naming what changed when it can. */
export function changedSince(entry: Entry): string {
  const whole = entry.changes.length > 1 ? " as a whole" : "";
  const names = entry.changed_since.map(
    (since) =>
      entry.changes.find((c) => c.table === since.table && c.row_id === since.row_id)?.name,
  );
  const named = names.filter((name) => name !== undefined && name !== null);
  let subject = `${String(names.length)} of the things it changed`;
  if (named.length === names.length && names.length <= 2)
    subject = named.map((n) => `"${n}"`).join(" and ");
  else if (entry.changes.length === 1) subject = "This";
  return `${subject} changed since, so it can't be undone${whole}.`;
}

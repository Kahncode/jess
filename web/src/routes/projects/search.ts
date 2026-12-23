// What a Projects address holds (features §19b): the view, the filters and the item open in the pane, so a filtered list
// can be reloaded and shared. The space follows the space switcher: one in the address wins, and choosing one writes
// both.

import type { Schemas } from "@/api/client";

export type Status = Schemas["Status"];
export type Owner = Schemas["Owner"];

/** The views that need no planned time, for an assistant called `name`. */
export function views(name: string) {
  return [
    { id: "all", label: "All" },
    { id: "waiting", label: "Waiting on someone" },
    { id: "jess", label: `${name} is doing` },
    { id: "due", label: "Due this month" },
  ] as const;
}
export type ViewId = ReturnType<typeof views>[number]["id"];

/** Who an item is for, the assistant called `name`. */
export function owners(name: string): readonly { id: Owner; label: string }[] {
  return [
    { id: "you", label: "You" },
    { id: "jess", label: name },
    { id: "together", label: "Together" },
  ];
}

export const STATUSES: readonly { id: Status; label: string }[] = [
  { id: "not_started", label: "Not started" },
  { id: "planned", label: "Planned" },
  { id: "in_progress", label: "In progress" },
  { id: "waiting", label: "Waiting" },
  { id: "paused", label: "Set aside" },
  { id: "done", label: "Done" },
  { id: "dropped", label: "Dropped" },
];

/** Still to do: neither done nor dropped. */
export const OPEN: readonly Status[] = [
  "not_started",
  "planned",
  "in_progress",
  "waiting",
  "paused",
];

export interface ProjectsSearch {
  /** Left out for All. */
  view?: Exclude<ViewId, "all"> | undefined;
  space?: string | undefined;
  project?: string | undefined;
  label?: string | undefined;
  who?: Owner | undefined;
  /** Left out: every open status. */
  status?: Status | undefined;
  /** The item open beside the list. */
  open?: string | undefined;
}

export type FilterName = "space" | "project" | "label" | "who" | "status";

const text = (value: unknown) =>
  typeof value === "string" && value.length > 0 && value.length <= 100 ? value : undefined;

function oneOf<T extends string>(value: unknown, allowed: readonly { id: T }[]): T | undefined {
  return allowed.find((entry) => entry.id === value)?.id;
}

/** The search of an address, with anything it doesn't know left out. */
export function parseSearch(raw: Record<string, unknown>): ProjectsSearch {
  const view = oneOf(raw.view, views(""));
  const found: ProjectsSearch = {
    view: view === "all" ? undefined : view,
    space: text(raw.space),
    project: text(raw.project),
    label: text(raw.label),
    who: oneOf(raw.who, owners("")),
    status: oneOf(raw.status, STATUSES),
    open: text(raw.open),
  };
  return Object.fromEntries(Object.entries(found).filter(([, value]) => value !== undefined));
}

/** Whether anything but the space narrows the list. */
export function narrowed(search: ProjectsSearch): boolean {
  return Boolean(search.view ?? search.project ?? search.label ?? search.who ?? search.status);
}

/** How many filters are set, for the phone's Filter button. */
export function filterCount(search: ProjectsSearch, space: string | null): number {
  return [space ?? undefined, search.project, search.label, search.who, search.status].filter(
    (value) => value !== undefined,
  ).length;
}

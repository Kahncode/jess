// The one filter of every view (features §19b): what an address holds of it, and what it finds. The API has the same,
// field by field (`jess/commands/items/filters.py`).

import type { Schemas } from "@/api/client";
import { OPEN, type Owner, owners, type Status, STATUSES } from "@/routes/projects/statuses";

type Item = Schemas["ItemSummary"];
export type KeptView = Schemas["KeptViewOut"];
export type Due = Schemas["DueWhen"];
export type PlannedWhen = Schemas["PlannedWhen"];

export interface Filter {
  space?: string | undefined;
  /** Everything under it. */
  project?: string | undefined;
  /** A life area. */
  label?: string | undefined;
  who?: Owner | undefined;
  /** Left out: every open status. */
  status?: Status | undefined;
  /** One of its planned times starts in this window. */
  window?: string | undefined;
  /** All that is under it or serves it. */
  goal?: string | undefined;
  due?: Due | undefined;
  planned?: PlannedWhen | undefined;
}
export type FilterName = keyof Filter;
export const FILTERS: readonly FilterName[] = [
  "space",
  "project",
  "label",
  "who",
  "status",
  "window",
  "goal",
  "due",
  "planned",
];

/** In an address: every space, whatever the one chosen on the device. */
export const EVERY_SPACE = "all";

export interface ViewAddress extends Filter {
  /** The kept view open. With filters beside it, they are what you changed since, all of them. */
  view?: string | undefined;
  /** What Jess called it, when you asked for it, and your words. */
  called?: string | undefined;
  asked?: string | undefined;
}

export const DUES: readonly { id: Due; label: string }[] = [
  { id: "this_month", label: "This month" },
];
export const PLANNED: readonly { id: PlannedWhen; label: string }[] = [
  { id: "today", label: "Today" },
  { id: "no_time", label: "No time yet" },
];

const text = (value: unknown, most = 100) =>
  typeof value === "string" && value.length > 0 && value.length <= most ? value : undefined;

function oneOf<T extends string>(value: unknown, allowed: readonly { id: T }[]): T | undefined {
  return allowed.find((entry) => entry.id === value)?.id;
}

/** Without what isn't set. */
function only<T extends object>(found: T): T {
  return Object.fromEntries(Object.entries(found).filter(([, value]) => value != null)) as T;
}

/** What an address says of the view, with anything it doesn't know left out. */
export function parseView(raw: Record<string, unknown>): ViewAddress {
  return only({
    space: text(raw.space),
    project: text(raw.project),
    label: text(raw.label),
    who: oneOf(raw.who, owners("")),
    status: oneOf(raw.status, STATUSES),
    window: text(raw.window),
    goal: text(raw.goal),
    due: oneOf(raw.due, DUES),
    planned: oneOf(raw.planned, PLANNED),
    view: text(raw.view),
    called: text(raw.called),
    asked: text(raw.asked, 200),
  });
}

/** The filters alone. */
export function filtersOf(from: Filter): Filter {
  return only(Object.fromEntries(FILTERS.map((name) => [name, from[name]])) as Filter);
}

/** Whether any filter is set; `but`: besides the space. */
export const isSet = (filter: Filter, but?: "space") =>
  FILTERS.some((name) => name !== but && filter[name] !== undefined);

export const isSame = (one: Filter, other: Filter) =>
  FILTERS.every((name) => one[name] === other[name]);

export const fromApi = (filter: KeptView["filter"]): Filter =>
  only({
    space: filter.space_id ?? undefined,
    project: filter.project_id ?? undefined,
    label: filter.label_id ?? undefined,
    who: filter.owner ?? undefined,
    status: filter.status ?? undefined,
    window: filter.window_id ?? undefined,
    goal: filter.goal_id ?? undefined,
    due: filter.due ?? undefined,
    planned: filter.planned ?? undefined,
  });

export const toApi = (filter: Filter): KeptView["filter"] => ({
  space_id: filter.space ?? null,
  project_id: filter.project ?? null,
  label_id: filter.label ?? null,
  owner: filter.who ?? null,
  status: filter.status ?? null,
  window_id: filter.window ?? null,
  goal_id: filter.goal ?? null,
  due: filter.due ?? null,
  planned: filter.planned ?? null,
});

/**
 * The address of a filter: it names every space too, so it is the same on a device where one is chosen. Without any
 * filter it does so only where one is (`device`), which would come back by itself.
 */
export function addressOf(filter: Filter, device: string | null): ViewAddress {
  const set = filtersOf(filter);
  return isSet(set, "space") || device ? { ...set, space: set.space ?? EVERY_SPACE } : set;
}

export type PresetId = "all" | "today" | "waiting" | "jess" | "no_time" | "due";

/** The views that come with the app, for an assistant called `name`: each a filter. */
export function presets(name: string): readonly { id: PresetId; label: string; filter: Filter }[] {
  return [
    { id: "all", label: "All", filter: {} },
    { id: "today", label: "Today", filter: { planned: "today" } },
    { id: "waiting", label: "Waiting on someone", filter: { status: "waiting" } },
    { id: "jess", label: `${name} is doing`, filter: { who: "jess" } },
    { id: "no_time", label: "No time yet", filter: { planned: "no_time" } },
    { id: "due", label: "Due this month", filter: { due: "this_month" } },
  ];
}

/** Today where you are, the last day of its month, and the day of a moment: all YYYY-MM-DD. */
export interface Dates {
  today: string;
  monthEnd: string;
  dayOf: (moment: string) => string;
}

/** The last day of the month of `today`, YYYY-MM-DD. */
export function endOfMonth(today: string): string {
  const [year = 0, month = 0] = today.split("-").map(Number);
  const last = new Date(Date.UTC(year, month, 0)).getUTCDate();
  return `${today.slice(0, 8)}${String(last).padStart(2, "0")}`;
}

/** All that is under `id`, at any depth, and with `serving` what serves any of it too. */
function below(items: readonly Item[], id: string, serving: boolean): ReadonlySet<string> {
  const under = new Map<string, string[]>();
  const put = (up: string, item: Item) => {
    under.set(up, [...(under.get(up) ?? []), item.id]);
  };
  for (const item of items) {
    if (item.parent_id) put(item.parent_id, item);
    if (serving) for (const goal of item.serves) put(goal, item);
  }
  const found = new Set<string>([id]);
  // A set grows while it is gone through, and goes through each once
  for (const each of found) for (const next of under.get(each) ?? []) found.add(next);
  found.delete(id);
  return found;
}

function isPlanned({ planned, status, owner }: Item, when: PlannedWhen, dates: Dates): boolean {
  if (when === "no_time") {
    const yours = owner !== "jess" && status !== "waiting" && status !== "paused";
    return planned === null && yours && OPEN.includes(status);
  }
  if (!planned) return false;
  const day = planned.starts_at ? dates.dayOf(planned.starts_at) : planned.on_date;
  return day === dates.today;
}

/**
 * Whether the filter finds an item. `kept`: those ticked while the list shows, which stay although they are done.
 */
export function finder(
  items: readonly Item[],
  filter: Filter,
  dates: Dates,
  kept: ReadonlySet<string> = new Set(),
): (item: Item) => boolean {
  const { space, project, label, who, status, window, goal, due, planned } = filter;
  const ofProject = project && below(items, project, false);
  const ofGoal = goal && below(items, goal, true);
  return (item) =>
    (status ? item.status === status : OPEN.includes(item.status) || kept.has(item.id)) &&
    (!space || item.space_id === space) &&
    (!ofProject || ofProject.has(item.id)) &&
    (!label || item.labels.some((each) => each.id === label)) &&
    (!who || item.owner === who) &&
    (!window || Boolean(item.planned?.window_ids.includes(window))) &&
    (!ofGoal || ofGoal.has(item.id)) &&
    (!due || (item.due !== null && item.due <= dates.monthEnd)) &&
    (!planned || isPlanned(item, planned, dates));
}

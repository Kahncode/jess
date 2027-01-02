// Projects' data (features §3, §19b): every item of the user, fetched once and followed live, then filtered and grouped
// here, so a filter answers at once on thousands of items. Grouped by the nearest project above each task; goals have
// their own rows.

import { api, dataOf, type Schemas } from "@/api/client";
import { liveQuery } from "@/shell/live";
import { type Dates, type Filter, finder, isSet } from "@/routes/views/filter";
import { OPEN, type Status } from "./statuses";

export type Item = Schemas["ItemSummary"];
export type Detail = Schemas["ItemDetail"];
export type NextStep = Schemas["NextStep"];
export type Label = Schemas["LabelView"];

// The API's largest page
const PAGE = 2000;
const ALL_STATUSES: Status[] = [...OPEN, "done", "dropped"];

async function allItems(withDropped: boolean): Promise<Item[]> {
  const items: Item[] = [];
  let offset: number | null = 0;
  while (offset !== null) {
    const query = { offset, limit: PAGE, status: withDropped ? ALL_STATUSES : null };
    const page: Schemas["ItemPageOut"] = dataOf(await api.GET("/api/items", { params: { query } }));
    items.push(...page.items);
    offset = page.next_offset ?? null;
  }
  return items;
}

/** Every item but the dropped ones, unless asked for. */
export const itemsQuery = (withDropped: boolean) =>
  liveQuery({
    queryKey: ["items", { withDropped }],
    queryFn: () => allItems(withDropped),
    tables: [
      "items",
      "item_labels",
      "item_links",
      "labels",
      "waiting_on",
      "series",
      "occurrences",
      "blocks",
      // The windows its planned times are in
      "windows",
      "time_ranges",
      "settings",
    ],
  });

/** One item with its parts. Its log takes comments, which write no row but their change set, and Jess's work on it none. */
export const itemQuery = (id: string) =>
  liveQuery({
    queryKey: ["item", id],
    queryFn: async () =>
      dataOf(await api.GET("/api/items/{item_id}", { params: { path: { item_id: id } } })),
    tables: ["change_sets", "item_work"],
  });

export const labelsQuery = liveQuery({
  queryKey: ["labels"],
  queryFn: async () => dataOf(await api.GET("/api/labels")),
  tables: ["labels"],
});

/** Shown as its own row and page header, never as a task. */
export const isGoal = (item: Pick<Item, "preset">) =>
  item.preset === "goal" || item.preset === "objective";
export const isProject = (item: Pick<Item, "preset">) => item.preset === "project";

export interface Group {
  /** Null: the tasks on their own. */
  project: Item | null;
  rows: Item[];
}

export interface Arranged {
  groups: Group[];
  goals: Item[];
  /** Every row, in the order shown: for moving with the keys. */
  order: Item[];
}

class Tree {
  private readonly byId: Map<string, Item>;

  constructor(items: readonly Item[]) {
    this.byId = new Map(items.map((item) => [item.id, item]));
  }

  /** The nearest project above the item, if any. */
  projectOf(item: Item): Item | null {
    for (let up = this.byId.get(item.parent_id ?? ""); up; up = this.byId.get(up.parent_id ?? "")) {
      if (isProject(up)) return up;
    }
    return null;
  }
}

interface Context {
  filter: Filter;
  dates: Dates;
  /** Items ticked while the list shows: they stay where they are. */
  kept: ReadonlySet<string>;
}

/** How many open tasks each of these filters finds, in their order. */
export function countTasks(
  items: readonly Item[],
  filters: readonly Filter[],
  dates: Dates,
): number[] {
  const tasks = items.filter((item) => !isProject(item) && !isGoal(item));
  return filters.map((filter) => tasks.filter(finder(items, filter, dates)).length);
}

/** The list as shown: the tasks found, by project, then the goals. */
export function arrange(items: readonly Item[], { filter, dates, kept }: Context): Arranged {
  const tree = new Tree(items);
  const matches = finder(items, filter, dates, kept);
  const whole = !isSet(filter, "space");
  const groups = new Map<string | null, Group>();
  // Projects first, in their order, so an empty one shows too while nothing narrows the list
  for (const item of items) {
    if (isProject(item) && whole && matches(item)) groups.set(item.id, { project: item, rows: [] });
  }
  for (const item of items) {
    if (isProject(item) || isGoal(item) || !matches(item)) continue;
    const project = tree.projectOf(item);
    const key = project?.id ?? null;
    const group = groups.get(key) ?? { project, rows: [] };
    group.rows.push(item);
    groups.set(key, group);
  }
  const alone = groups.get(null);
  groups.delete(null);
  const list = [...groups.values(), ...(alone ? [alone] : [])];
  const goals = whole ? items.filter((item) => isGoal(item) && matches(item)) : [];
  return {
    groups: list,
    goals,
    order: [...list.flatMap((group) => group.rows), ...goals],
  };
}

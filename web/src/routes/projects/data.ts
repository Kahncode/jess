// Projects' data (features §3, §19b): every item of the user, fetched once and followed live, then filtered and grouped
// here, so a filter answers at once on thousands of items. Grouped by the nearest project above each task; goals have
// their own rows.

import { api, dataOf, type Schemas } from "@/api/client";
import { liveQuery } from "@/shell/live";
import { narrowed, OPEN, type ProjectsSearch, type Status, type ViewId } from "./search";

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
  /** The items each view finds in the space, whatever the other filters. */
  counts: Record<ViewId, number>;
  /** Every row, in the order shown: for moving with the keys. */
  order: Item[];
}

/** The last day of the month of `today`, YYYY-MM-DD. */
export function endOfMonth(today: string): string {
  const [year = 0, month = 0] = today.split("-").map(Number);
  const last = new Date(Date.UTC(year, month, 0)).getUTCDate();
  return `${today.slice(0, 8)}${String(last).padStart(2, "0")}`;
}

const VIEW_TESTS: Record<ViewId, (item: Item, monthEnd: string) => boolean> = {
  all: () => true,
  waiting: (item) => item.status === "waiting",
  jess: (item) => item.owner === "jess",
  // What is due by the end of the month, overdue included
  due: (item, monthEnd) => item.due !== null && item.due <= monthEnd,
};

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

  /** Whether the item is under `id`, at any depth. */
  isUnder(item: Item, id: string): boolean {
    for (let up = this.byId.get(item.parent_id ?? ""); up; up = this.byId.get(up.parent_id ?? "")) {
      if (up.id === id) return true;
    }
    return false;
  }
}

interface Context {
  search: ProjectsSearch;
  space: string | null;
  monthEnd: string;
  /** Items ticked while the list shows: they stay where they are. */
  kept: ReadonlySet<string>;
}

function shownStatus(item: Item, { search, kept }: Context): boolean {
  if (search.status) return item.status === search.status;
  return OPEN.includes(item.status) || kept.has(item.id);
}

function matches(item: Item, tree: Tree, context: Context): boolean {
  const { search, space, monthEnd } = context;
  if (space !== null && item.space_id !== space) return false;
  if (!shownStatus(item, context)) return false;
  if (search.project && !tree.isUnder(item, search.project)) return false;
  if (search.label && !item.labels.some((label) => label.id === search.label)) return false;
  if (search.who && item.owner !== search.who) return false;
  return VIEW_TESTS[search.view ?? "all"](item, monthEnd);
}

function countViews(items: readonly Item[], space: string | null, monthEnd: string) {
  const counts: Record<ViewId, number> = { all: 0, waiting: 0, jess: 0, due: 0 };
  for (const item of items) {
    if (isProject(item) || isGoal(item) || !OPEN.includes(item.status)) continue;
    if (space !== null && item.space_id !== space) continue;
    for (const view of Object.keys(counts) as ViewId[])
      if (VIEW_TESTS[view](item, monthEnd)) counts[view]++;
  }
  return counts;
}

/** The list as shown: the tasks found, by project, then the goals. */
export function arrange(items: readonly Item[], context: Context): Arranged {
  const tree = new Tree(items);
  const whole = !narrowed(context.search);
  const groups = new Map<string | null, Group>();
  // Projects first, in their order, so an empty one shows too while nothing narrows the list
  for (const item of items) {
    if (isProject(item) && whole && matches(item, tree, context))
      groups.set(item.id, { project: item, rows: [] });
  }
  for (const item of items) {
    if (isProject(item) || isGoal(item) || !matches(item, tree, context)) continue;
    const project = tree.projectOf(item);
    const key = project?.id ?? null;
    const group = groups.get(key) ?? { project, rows: [] };
    group.rows.push(item);
    groups.set(key, group);
  }
  const alone = groups.get(null);
  groups.delete(null);
  const list = [...groups.values(), ...(alone ? [alone] : [])];
  const goals = whole ? items.filter((item) => isGoal(item) && matches(item, tree, context)) : [];
  return {
    groups: list,
    goals,
    counts: countViews(items, context.space, context.monthEnd),
    order: [...list.flatMap((group) => group.rows), ...goals],
  };
}

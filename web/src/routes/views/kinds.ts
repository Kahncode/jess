// What each filter is called, what it can be, and how what is set is said (features §19b).

import { useQuery } from "@tanstack/react-query";

import { useAssistant } from "@/lib/theme";
import { isGoal, isProject, type Item, labelsQuery } from "@/routes/projects/data";
import { OPEN, owners, STATUSES } from "@/routes/projects/statuses";
import { windowsQuery } from "@/routes/windows/data";
import { spacesQuery } from "@/shell/queries";
import { DUES, type Filter, type FilterName, FILTERS, PLANNED } from "./filter";

interface Option {
  id: string;
  label: string;
}

export interface Kind {
  title: string;
  options: readonly Option[];
  /** What it is called although it isn't offered, such as a project that is done. */
  named?: readonly Option[] | undefined;
  /** False while what it can be isn't read yet. */
  known: boolean;
}
export type Kinds = Record<FilterName, Kind>;

const titled = (items: readonly Item[]) => items.map(({ id, title }) => ({ id, label: title }));

/** Each filter with its choices: the projects and goals of the space shown, the labels in use. */
export function useKinds(filter: Filter, items: readonly Item[] | undefined): Kinds {
  const { data: spaces } = useQuery(spacesQuery);
  const { data: labels } = useQuery(labelsQuery);
  const { data: windows } = useQuery(windowsQuery);
  const { name } = useAssistant();
  const all = items ?? [];
  const here = all.filter(
    ({ status, space_id }) => OPEN.includes(status) && (!filter.space || space_id === filter.space),
  );
  const fixed = (title: string, options: readonly Option[]) => ({ title, options, known: true });
  const read = (title: string, rows: readonly { id: string; name: string }[] | undefined) => ({
    title,
    options: (rows ?? []).map((row) => ({ id: row.id, label: row.name })),
    known: rows !== undefined,
  });
  const ofItems = (title: string, is: (item: Item) => boolean) => ({
    title,
    options: titled(here.filter(is)),
    named: titled(all.filter((item) => is(item) && item.status !== "dropped")),
    known: items !== undefined,
  });
  return {
    space: read("Space", spaces),
    project: ofItems("Project", isProject),
    label: read(
      "Label",
      labels?.filter((label) => label.state === "in_use"),
    ),
    who: fixed("Who", owners(name)),
    status: fixed("Status", STATUSES),
    window: read("Time of day", windows),
    goal: ofItems("Goal", isGoal),
    due: fixed("Due", DUES),
    planned: fixed("When", PLANNED),
  };
}

/** What a filter's value is called: null once it is gone, "…" until it is read. */
export function valueOf({ options, named = [], known }: Kind, id: string): string | null {
  const found = [...options, ...named].find((option) => option.id === id);
  return found?.label ?? (known ? null : "…");
}

/** The filters set, in words: "Label: Home". */
export const setWords = (filter: Filter, kinds: Kinds): string[] =>
  FILTERS.flatMap((name) => {
    const id = filter[name];
    return id ? [`${kinds[name].title}: ${valueOf(kinds[name], id) ?? "gone"}`] : [];
  });

/** What the filters name that is there no more: "label". */
export const goneOf = (filter: Filter, kinds: Kinds): string[] =>
  FILTERS.filter((name) => {
    const id = filter[name];
    return id !== undefined && valueOf(kinds[name], id) === null;
  }).map((name) => kinds[name].title.toLowerCase());

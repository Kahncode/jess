// The filters (plan-projects.js): space, project, label, who and status. One not set opens its choices; one set says
// its value and takes it off. On a phone they sit behind Filter.

import { useQuery } from "@tanstack/react-query";

import { Icon } from "@/components/icon";
import { spacesQuery } from "@/shell/queries";
import { useAssistant } from "@/lib/theme";
import { isProject, type Item, labelsQuery } from "./data";
import { type Entry, MenuButton } from "./menu";
import { type FilterName, OPEN, owners, type ProjectsSearch, STATUSES } from "./search";

export interface FilterProps {
  search: ProjectsSearch;
  /** The space shown: the address's, else the one chosen on this device. */
  space: string | null;
  items: readonly Item[];
  onFilter: (name: FilterName, value: string | undefined) => void;
}

interface Option {
  id: string;
  label: string;
}

function Filter({
  name,
  title,
  value,
  options,
  onFilter,
}: {
  name: FilterName;
  title: string;
  value: string | undefined;
  options: Option[];
  onFilter: FilterProps["onFilter"];
}) {
  const chosen = options.find((option) => option.id === value);
  if (value !== undefined)
    return (
      <button
        type="button"
        className="btn sm p-on"
        aria-label={`${title}: ${chosen?.label ?? "…"}. Take this filter off`}
        onClick={() => {
          onFilter(name, undefined);
        }}
      >
        {title}: {chosen?.label ?? "…"}
        <Icon name="close" />
      </button>
    );
  const entries: Entry[] = options.map((option) => ({
    key: option.id,
    label: option.label,
    onChoose: () => {
      onFilter(name, option.id);
    },
  }));
  return (
    <MenuButton
      label={title}
      content={
        <>
          {title}
          <Icon name="down" />
        </>
      }
      entries={entries}
    />
  );
}

/** Each filter's choices: the projects of the space shown, the labels in use. */
function useOptions(space: string | null, items: readonly Item[]): Record<FilterName, Option[]> {
  const { data: spaces = [] } = useQuery(spacesQuery);
  const { data: labels = [] } = useQuery(labelsQuery);
  const { name } = useAssistant();
  const projects = items.filter(
    (item) =>
      isProject(item) && OPEN.includes(item.status) && (space === null || item.space_id === space),
  );
  return {
    space: spaces.map((s) => ({ id: s.id, label: s.name })),
    project: projects.map((p) => ({ id: p.id, label: p.title })),
    label: labels.filter((l) => l.state === "in_use").map((l) => ({ id: l.id, label: l.name })),
    who: [...owners(name)],
    status: [...STATUSES],
  };
}

const TITLES: [FilterName, string][] = [
  ["space", "Space"],
  ["project", "Project"],
  ["label", "Label"],
  ["who", "Who"],
  ["status", "Status"],
];

export function Filters({
  search,
  space,
  items,
  onFilter,
  shown,
  names,
}: FilterProps & {
  shown: boolean;
  /** Those to offer; every one when left out. */
  names?: readonly FilterName[];
}) {
  const options = useOptions(space, items);
  const values: Record<FilterName, string | undefined> = {
    space: space ?? undefined,
    project: search.project,
    label: search.label,
    who: search.who,
    status: search.status,
  };
  return (
    <div className="p-filters" role="group" aria-label="Filters" data-shown={shown}>
      {TITLES.filter(([name]) => !names || names.includes(name)).map(([name, title]) => (
        <Filter
          key={name}
          name={name}
          title={title}
          value={values[name]}
          options={options[name]}
          onFilter={onFilter}
        />
      ))}
    </div>
  );
}

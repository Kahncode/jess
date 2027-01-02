// The filters of a view (plan-projects.js), the same over the list and the week: one not set opens its choices, one set
// says its value and takes it off. The rarer ones are under More until they are set. On a phone they sit behind Filter.

import { Icon } from "@/components/icon";
import { type Entry, MenuButton } from "@/routes/projects/menu";
import { type Filter, type FilterName, FILTERS } from "./filter";
import { type Kind, type Kinds, valueOf } from "./kinds";

const ALWAYS: readonly FilterName[] = ["space", "project", "label", "who", "status"];

type OnFilter = (name: FilterName, value: string | undefined) => void;

function Chip({ kind, id, onOff }: { kind: Kind; id: string; onOff: () => void }) {
  const words = `${kind.title}: ${valueOf(kind, id) ?? "gone"}`;
  return (
    <button
      type="button"
      className="btn sm p-on"
      aria-label={`${words}. Take this filter off`}
      onClick={onOff}
    >
      {words}
      <Icon name="close" />
    </button>
  );
}

function Choices({ title, entries, label }: { title: string; entries: Entry[]; label?: string }) {
  return (
    <MenuButton
      label={label ?? title}
      ariaLabel={label}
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

const entriesOf = (name: FilterName, kind: Kind, onFilter: OnFilter, full = false): Entry[] =>
  kind.options.map((option) => ({
    key: `${name}:${option.id}`,
    label: full ? `${kind.title}: ${option.label}` : option.label,
    onChoose: () => {
      onFilter(name, option.id);
    },
  }));

export function Filters({
  filter,
  kinds,
  onFilter,
}: {
  filter: Filter;
  kinds: Kinds;
  onFilter: OnFilter;
}) {
  const rest = FILTERS.filter((name) => !ALWAYS.includes(name) && !filter[name]);
  const more = rest
    .map((name) => entriesOf(name, kinds[name], onFilter, true))
    .filter((entries) => entries.length)
    .flatMap((entries, i): Entry[] => (i ? ["line", ...entries] : entries));
  return (
    <>
      {FILTERS.map((name) => {
        const [id, kind] = [filter[name], kinds[name]];
        if (id)
          return (
            <Chip
              key={name}
              kind={kind}
              id={id}
              onOff={() => {
                onFilter(name, undefined);
              }}
            />
          );
        if (!ALWAYS.includes(name)) return null;
        return <Choices key={name} title={kind.title} entries={entriesOf(name, kind, onFilter)} />;
      })}
      {more.length > 0 && <Choices title="More" label="More filters" entries={more} />}
    </>
  );
}

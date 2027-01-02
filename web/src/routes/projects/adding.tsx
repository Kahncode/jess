// Adding by hand (plan-projects.js): a task, project or goal from its name alone. Enter adds it and leaves the field
// empty and in focus for the next one; the project or space chosen stays.

import { useQuery } from "@tanstack/react-query";

import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import { Segmented } from "@/components/segmented";
import { Warning } from "@/components/surfaces";
import { spacesQuery } from "@/shell/queries";
import { isProject, type Item } from "./data";
import { EMPTY } from "./goals/measure-draft";
import { MeasureFields } from "./goals/measure-fields";
import { measureText } from "./goals/words";
import { MenuButton } from "./menu";
import { OPEN } from "./statuses";
import { type Draft, type Kind, KINDS, type Place, useAdding } from "./use-adding";
import { length } from "./words";

const EXAMPLES: Record<Kind, string> = {
  task: "Call the plumber",
  project: "Paint the hallway",
  goal: "Read 12 books this year",
};
const LENGTHS = [5, 10, 15, 20, 30, 45, 60, 90, 120, 180, 240];

export interface AddingProps {
  items: readonly Item[];
  /** Where a new item goes unless changed: the project and the space the list shows. */
  project: string | undefined;
  space: string | null;
  onClose: () => void;
}

function Value({
  name,
  text,
  icon = "down",
}: {
  name: string;
  text: string;
  icon?: "down" | "close";
}) {
  return (
    <>
      <span className="muted">{name}</span> {text}
      <Icon name={icon} />
    </>
  );
}

function PlaceFields({
  kind,
  items,
  place,
  onPlace,
}: {
  kind: Kind;
  items: readonly Item[];
  place: Place;
  onPlace: (p: Place) => void;
}) {
  const { data: spaces = [] } = useQuery(spacesQuery);
  const projects = items.filter((item) => isProject(item) && OPEN.includes(item.status));
  const project = projects.find((p) => p.id === place.project);
  const space = spaces.find((s) => s.id === place.space) ?? spaces[0];
  const spaceField = (
    <MenuButton
      label="Space"
      content={<Value name="Space" text={space?.name ?? ""} />}
      entries={spaces.map((s) => ({
        key: s.id,
        label: s.name,
        checked: s.id === space?.id,
        onChoose: () => {
          onPlace({ ...place, space: s.id });
        },
      }))}
    />
  );
  if (kind !== "task") return spaces.length > 1 ? spaceField : null;
  const entries = [{ id: null, title: "On its own" }, ...projects].map((p) => ({
    key: p.id ?? "alone",
    label: p.title,
    checked: p.id === (project?.id ?? null),
    onChoose: () => {
      onPlace({ ...place, project: p.id });
    },
  }));
  return (
    <>
      <MenuButton
        label="Project"
        content={<Value name="Project" text={project?.title ?? "On its own"} />}
        entries={entries}
      />
      {!project && spaces.length > 1 && spaceField}
    </>
  );
}

/** Opens how it is measured; pressed again, it is left for Jess to ask. */
function MeasureButton({ draft, setDraft }: { draft: Draft; setDraft: (d: Draft) => void }) {
  const { measure } = draft;
  const said = measure?.name.trim();
  const text = said ? measureText({ name: said, unit: measure?.unit.trim() ?? null }) : "Not set";
  return (
    <button
      type="button"
      className="btn sm"
      aria-expanded={measure !== null}
      onClick={() => {
        setDraft({ ...draft, measure: measure ? null : EMPTY });
      }}
    >
      <Value name="Measure" text={text} icon={measure ? "close" : "down"} />
    </button>
  );
}

function Details({
  draft,
  setDraft,
  items,
}: {
  draft: Draft;
  setDraft: (d: Draft) => void;
  items: readonly Item[];
}) {
  const { kind, takes } = draft;
  return (
    <div className="flex flex-wrap gap-2">
      <PlaceFields
        kind={kind}
        items={items}
        place={draft.place}
        onPlace={(place) => {
          setDraft({ ...draft, place });
        }}
      />
      <label className="btn sm p-date">
        <span className="muted">{kind === "goal" ? "By" : "Due"}</span>
        <input
          type="date"
          value={draft.due}
          onChange={(event) => {
            setDraft({ ...draft, due: event.target.value });
          }}
        />
      </label>
      {kind === "goal" && <MeasureButton draft={draft} setDraft={setDraft} />}
      {kind === "task" && (
        <MenuButton
          label="Takes"
          content={<Value name="Takes" text={takes ? length(takes) : "Not set"} />}
          entries={[null, ...LENGTHS].map((minutes) => ({
            key: String(minutes),
            label: minutes ? length(minutes) : "Not set",
            checked: minutes === takes,
            onChoose: () => {
              setDraft({ ...draft, takes: minutes });
            },
          }))}
        />
      )}
    </div>
  );
}

export function Adding({ items, project, space, onClose }: AddingProps) {
  const { draft, setDraft, failed, problem, add } = useAdding(project, space);
  return (
    <form className="card p-adding" aria-label="Add" onSubmit={add}>
      <Segmented
        label="Kind"
        segments={[...KINDS]}
        value={draft.kind}
        onChange={(id) => {
          setDraft({ ...draft, kind: id as Kind });
        }}
      />
      <span className="field">
        <input
          aria-label="Name"
          placeholder={EXAMPLES[draft.kind]}
          value={draft.name}
          autoFocus
          onChange={(event) => {
            setDraft({ ...draft, name: event.target.value });
          }}
          onKeyDown={(event) => {
            if (event.key === "Escape") onClose();
          }}
        />
      </span>
      <Details draft={draft} setDraft={setDraft} items={items} />
      {draft.kind === "goal" && draft.measure && (
        <MeasureFields
          draft={draft.measure}
          onDraft={(measure) => {
            setDraft({ ...draft, measure });
          }}
        />
      )}
      {problem && <Warning>{problem}</Warning>}
      {failed.length > 0 && (
        <Warning>
          I couldn&apos;t add {failed.map((name) => `"${name}"`).join(", ")}. Try again.
        </Warning>
      )}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" variant="primary" action="add">
          Add
        </Button>
        <Button action="close" onClick={onClose}>
          Close
        </Button>
      </div>
    </form>
  );
}

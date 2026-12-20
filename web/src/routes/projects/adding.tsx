// Adding by hand (plan-projects.js): a task, project or goal from its name alone. Enter adds it and leaves the field
// empty and in focus for the next one; the project or space chosen stays.

import { useQuery } from "@tanstack/react-query";
import { type SubmitEvent, useState } from "react";

import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import { Segmented } from "@/components/segmented";
import { Warning } from "@/components/surfaces";
import { spacesQuery } from "@/shell/queries";
import { isProject, type Item } from "./data";
import { MenuButton } from "./menu";
import { OPEN } from "./search";
import { length } from "./words";
import { type NewItem, useItemWrites } from "./writes";

const KINDS = [
  { id: "task", label: "Task" },
  { id: "project", label: "Project" },
  { id: "goal", label: "Goal" },
] as const;
type Kind = (typeof KINDS)[number]["id"];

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

function Value({ name, text }: { name: string; text: string }) {
  return (
    <>
      <span className="muted">{name}</span> {text}
      <Icon name="down" />
    </>
  );
}

interface Place {
  project: string | null;
  space: string | null;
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

interface Draft {
  kind: Kind;
  place: Place;
  due: string;
  takes: number | null;
}

/** What the form holds, and adding it: the name empties at once, and the write goes on without it. */
function useAdding(project: string | undefined, space: string | null) {
  const writes = useItemWrites();
  const { data: spaces = [] } = useQuery(spacesQuery);
  const [name, setName] = useState("");
  const [draft, setDraft] = useState<Draft>({
    kind: "task",
    place: { project: project ?? null, space },
    due: "",
    takes: null,
  });
  const [failed, setFailed] = useState<string | null>(null);
  const add = (event: SubmitEvent) => {
    event.preventDefault();
    const title = name.trim();
    const { kind, place, due, takes } = draft;
    const inProject = kind === "task" ? place.project : null;
    const spaceId = place.space ?? spaces[0]?.id ?? null;
    if (!title || (!inProject && !spaceId)) return;
    const body: NewItem = {
      title,
      body: "",
      preset: kind,
      ...(inProject ? { parent_id: inProject } : { space_id: spaceId }),
      ...(due ? { due } : {}),
      ...(takes && kind === "task" ? { estimate_min: takes } : {}),
    };
    setName("");
    setDraft({ ...draft, due: "", takes: null });
    writes.create(body).catch(() => {
      setFailed(title);
    });
  };
  return { name, setName, draft, setDraft, failed, add };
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
  const { name, setName, draft, setDraft, failed, add } = useAdding(project, space);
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
          value={name}
          autoFocus
          onChange={(event) => {
            setName(event.target.value);
          }}
          onKeyDown={(event) => {
            if (event.key === "Escape") onClose();
          }}
        />
      </span>
      <Details draft={draft} setDraft={setDraft} items={items} />
      {failed && <Warning>I couldn&apos;t add &quot;{failed}&quot;. Try again.</Warning>}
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

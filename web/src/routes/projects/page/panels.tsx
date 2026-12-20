// What the More menu opens (plan-item-1-more.js): who you wait for, the labels to tap on and off, where to move it.

import { useQuery } from "@tanstack/react-query";
import { type SubmitEvent, useState } from "react";

import { Button } from "@/components/button";
import { useFormat } from "@/shell/format";
import { spacesQuery } from "@/shell/queries";
import { type Detail, isProject, itemsQuery, labelsQuery } from "../data";
import { Menu } from "../menu";
import { OPEN } from "../search";
import type { More } from "./more";

/** A week from today, YYYY-MM-DD, as a first chase date. */
function inAWeek(today: string): string {
  const [year = 0, month = 1, day = 1] = today.split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, day + 7)).toISOString().slice(0, 10);
}

function Field({
  label,
  short,
  onValue,
  ...input
}: {
  label: string;
  short?: boolean;
  onValue: (value: string) => void;
} & React.ComponentProps<"input">) {
  return (
    <label className={short ? "p-field short" : "p-field"}>
      <span className="label">{label}</span>
      <span className="field">
        <input
          required
          {...input}
          onChange={(event) => {
            onValue(event.target.value);
          }}
        />
      </span>
    </label>
  );
}

export function WaitPanel({ item, more }: { item: Detail; more: More }) {
  const format = useFormat();
  const [who, setWho] = useState(item.wait?.who ?? "");
  const [what, setWhat] = useState(item.wait?.what ?? "");
  const [chase, setChase] = useState(item.wait?.chase_on ?? inAWeek(format.dayKey(new Date())));
  const close = () => {
    more.setPanel(null);
  };
  const wait = (event: SubmitEvent) => {
    event.preventDefault();
    close();
    more.run((w) => w.wait(item.id, { who: who.trim(), what: what.trim(), chase_on: chase }));
  };
  return (
    <form className="card" aria-label="Who are you waiting for?" onSubmit={wait}>
      <h3>Who are you waiting for?</h3>
      <Field label="Who" value={who} maxLength={200} autoFocus onValue={setWho} />
      <Field label="For what" value={what} maxLength={500} onValue={setWhat} />
      <Field label="Chase on" type="date" short value={chase} onValue={setChase} />
      <div className="flex flex-wrap gap-2">
        <Button type="submit" action="later">
          Wait
        </Button>
        <Button action="close" onClick={close}>
          Leave it
        </Button>
      </div>
      <p className="small muted">It stays yours. When the wait ends, it&apos;s back with you.</p>
    </form>
  );
}

/** A new name makes a new label, or takes the one of that name whatever its case. */
function NewLabel({ item, more }: { item: Detail; more: More }) {
  const [name, setName] = useState("");
  const add = (event: SubmitEvent) => {
    event.preventDefault();
    const typed = name.trim();
    if (!typed) return;
    setName("");
    more.run((w) => w.label(item.id, { name: typed }));
  };
  return (
    <form className="flex gap-2" onSubmit={add}>
      <span className="field grow">
        <input
          aria-label="New label"
          placeholder="New label"
          maxLength={40}
          value={name}
          onChange={(e) => {
            setName(e.target.value);
          }}
        />
      </span>
      <Button type="submit" action="add">
        Add
      </Button>
    </form>
  );
}

/** Yours to tap on and off. */
export function LabelsPanel({ item, more }: { item: Detail; more: More }) {
  const { data: labels = [] } = useQuery(labelsQuery);
  const on = new Set(item.labels.map((label) => label.id));
  const shown = [...labels.filter((l) => l.state === "in_use"), ...item.labels].filter(
    (label, i, all) => all.findIndex((l) => l.id === label.id) === i,
  );
  const toggle = (id: string) => {
    more.run((w) => (on.has(id) ? w.unlabel(item.id, id) : w.label(item.id, { label_id: id })));
  };
  return (
    <div className="card" role="group" aria-label="Labels">
      <h3>Labels</h3>
      <div className="flex flex-wrap gap-2">
        {shown.map((label) => (
          <button
            key={label.id}
            type="button"
            className={on.has(label.id) ? "btn sm p-on" : "btn sm"}
            aria-pressed={on.has(label.id)}
            onClick={() => {
              toggle(label.id);
            }}
          >
            {label.name}
          </button>
        ))}
      </div>
      <NewLabel item={item} more={more} />
      <div>
        <Button
          action="confirm"
          onClick={() => {
            more.setPanel(null);
          }}
        >
          Done
        </Button>
      </div>
    </div>
  );
}

/** Where it can go: another project, not under itself, or on its own in a space. */
export function MovePanel({ item, more }: { item: Detail; more: More }) {
  const { data: items = [] } = useQuery(itemsQuery(false));
  const { data: spaces = [] } = useQuery(spacesQuery);
  const byId = new Map(items.map((i) => [i.id, i]));
  const isInside = (id: string | null): boolean =>
    id !== null && (id === item.id || isInside(byId.get(id)?.parent_id ?? null));
  const withProjects = item.preset === "task" || item.parent !== null;
  const projects = withProjects
    ? items.filter(
        (p) =>
          isProject(p) && OPEN.includes(p.status) && p.id !== item.parent_id && !isInside(p.id),
      )
    : [];
  const alone = spaces.filter((s) => item.parent !== null || s.id !== item.space_id);
  const toSpace = (spaceId: string) => {
    more.run(async (w) => {
      if (item.parent !== null) await w.parent(item.id, null);
      if (spaceId !== item.space_id) await w.space(item.id, spaceId);
    });
  };
  return (
    <div>
      <Menu
        label="Move to"
        onClose={() => {
          more.setPanel(null);
        }}
        entries={[
          ...projects.map((p) => ({
            key: p.id,
            label: p.title,
            icon: "folder" as const,
            onChoose: () => {
              more.run((w) => w.parent(item.id, p.id));
            },
          })),
          ...(projects.length && alone.length ? ["line" as const] : []),
          ...alone.map((s) => ({
            key: s.id,
            label: `On its own in ${s.name}`,
            onChoose: () => {
              toSpace(s.id);
            },
          })),
        ]}
      />
    </div>
  );
}

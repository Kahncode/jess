// What is under an item (plan-item-2-page.js): a project's progress, and its tasks or a task's subtasks, open first,
// each with its box. Adding one keeps the field ready for the next.

import { type SubmitEvent, useState } from "react";

import { Button } from "@/components/button";
import { Warning } from "@/components/surfaces";
import { useFormat } from "@/shell/format";
import { type Detail, isGoal, type Item } from "../data";
import { isHabit } from "../goals/habits";
import { OPEN } from "../statuses";
import { NextStepLine } from "../next-step";
import type { Finish } from "../use-finish";
import { dueDay, progressLine, statusWord } from "../words";
import { useItemWrites } from "../writes";

export function ProgressPart({ item }: { item: Detail }) {
  const line = progressLine(item);
  const progress = item.progress;
  if (!line || !progress) return null;
  return (
    <section className="p-section" aria-label="Progress">
      <div className="p-big">
        {item.done_kind === "finite" && (
          <span className="meter" aria-hidden="true">
            <i style={{ width: `${String(progress.share_done * 100)}%` }} />
          </span>
        )}
        <span className="num">{line.text}</span>
      </div>
      <NextStepLine item={item} />
      {line.note && <p className="small muted">{line.note}</p>}
    </section>
  );
}

export function AddUnder({
  item,
  label,
  onClose,
}: {
  item: Detail;
  label: string;
  onClose: () => void;
}) {
  const writes = useItemWrites();
  const [name, setName] = useState("");
  const [failed, setFailed] = useState<string | null>(null);
  const add = (event: SubmitEvent) => {
    event.preventDefault();
    const title = name.trim();
    if (!title) return;
    setName("");
    writes.create({ title, body: "", parent_id: item.id, preset: "task" }).catch(() => {
      setFailed(title);
    });
  };
  return (
    <form className="grid gap-2" aria-label={label} onSubmit={add}>
      <div className="flex gap-2">
        <span className="field grow">
          <input
            aria-label={label}
            placeholder={label}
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
        <Button type="submit" action="add">
          Add
        </Button>
      </div>
      {failed && <Warning>I couldn&apos;t add &quot;{failed}&quot;. Try again.</Warning>}
    </form>
  );
}

export function Child({
  child,
  finish,
  onOpen,
  onAsk,
  when,
}: {
  child: Item;
  /** At its end, in place of its due day or its state. */
  when?: string | undefined;
  finish: Finish;
  onOpen: (id: string) => void;
  /** Once finishing it asks first: goes to the page with the question. Left out when it shows beside the list. */
  onAsk?: (id: string) => void;
}) {
  const format = useFormat();
  const done = child.status === "done";
  const right =
    when ??
    (child.due
      ? dueDay(format, child.due)
      : OPEN.includes(child.status)
        ? ""
        : statusWord(child.status));
  return (
    <div className="item p-small" data-state={done ? "done" : "open"}>
      <button
        type="button"
        className="check"
        aria-pressed={done}
        aria-label={`Done: ${child.title}`}
        disabled={child.status === "dropped"}
        onClick={() =>
          void finish.toggle(child, () => {
            onAsk?.(child.id);
          })
        }
      />
      <button
        type="button"
        className="p-name grow"
        onClick={() => {
          onOpen(child.id);
        }}
      >
        {child.title}
      </button>
      <span className="small muted num">{right}</span>
    </div>
  );
}

export function TasksPart({
  item,
  adding,
  finish,
  onOpen,
  onAdded,
}: {
  item: Detail;
  adding: boolean;
  finish: Finish;
  onOpen: (id: string) => void;
  onAdded: () => void;
}) {
  const label = item.preset === "task" ? "Add a subtask" : "Add a task";
  // Under a goal, its key results and its habits are in What gets you there
  const tasks = isGoal(item)
    ? item.children.filter((c) => !isGoal(c) && !isHabit(c))
    : item.children;
  const open = tasks.filter((c) => OPEN.includes(c.status));
  const closed = tasks.filter((c) => c.status === "done");
  if (!adding && !open.length && !closed.length) return null;
  return (
    <section className="p-section" aria-label={item.preset === "task" ? "Subtasks" : "Tasks"}>
      <h2>{item.preset === "task" ? "Subtasks" : "Tasks"}</h2>
      {adding && <AddUnder item={item} label={label} onClose={onAdded} />}
      <div>
        {[...open, ...closed].map((child) => (
          <Child key={child.id} child={child} finish={finish} onOpen={onOpen} onAsk={onOpen} />
        ))}
      </div>
    </section>
  );
}

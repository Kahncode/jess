// The tasks of the evening wrap (features §10, §12): what slipped, each with its new time, "I did it" and Change, and
// one Undo for all; and what got done, with how long some of it took.

import { useQuery } from "@tanstack/react-query";
import { useRef, useState } from "react";

import { api, type Schemas } from "@/api/client";
import { Button } from "@/components/button";
import { ActionIcon } from "@/components/icon";
import { Segmented } from "@/components/segmented";
import { timeOrWhen } from "@/routes/inbox/time-words";
import { itemQuery } from "@/routes/projects/data";
import { useFinish } from "@/routes/projects/use-finish";
import { listed } from "@/routes/projects/when/words";
import type { PartRow } from "@/routes/routines/runs";
import { useFormat } from "@/shell/format";
import { useSay, useUndo, useWrite } from "@/shell/undo-context";
import { DidIt, Finishing } from "./did-it";
import { otherDayQuery } from "./data";
import { LinkRow, Section } from "./parts";
import { UndoIt } from "./routine-part";
import type { Slipped } from "./slipped";

type Took = Schemas["Took"];
const itemAt = (id: string) => `/projects/${encodeURIComponent(id)}`;

/** Where its new time is changed: its block in the Week, else its own page. */
function useChangeAt({ item_id: id, now }: Slipped, zone: string): string {
  const day = useFormat().dayKey(now?.starts_at ?? new Date());
  const { data } = useQuery({ ...otherDayQuery(day, zone), enabled: now !== null });
  const block = data?.view.tasks.find(
    (task) =>
      task.item_id === id &&
      task.starts_at !== null &&
      Date.parse(task.starts_at) === Date.parse(now?.starts_at ?? ""),
  );
  return block ? `/week?day=${day}&open=${encodeURIComponent(block.id)}` : itemAt(id);
}

const whyOf = ({ taken_by: by }: Slipped) =>
  by.length ? `${listed(by.map((name) => `"${name}"`))} took its time` : "Not ticked";

function SlippedTask({
  task,
  zone,
  readOnly,
  finish,
}: {
  task: Slipped;
  zone: string;
  readOnly: boolean;
  finish: ReturnType<typeof useFinish>;
}) {
  const format = useFormat();
  const change = useChangeAt(task, zone);
  const { item_id: id, title, now } = task;
  return (
    <div className="slip" role="group" aria-label={title}>
      <LinkRow
        title={title}
        note={whyOf(task)}
        right={now ? timeOrWhen(format, now.starts_at) : "No new time yet"}
        href={itemAt(id)}
      />
      {!readOnly && (
        <div className="flex flex-wrap items-center gap-2">
          <DidIt id={id} title={title} finish={finish} />
          <a className="btn sm" href={change} aria-label={`Change the time of ${title}`}>
            <ActionIcon action="edit" />
            Change
          </a>
        </div>
      )}
    </div>
  );
}

const UNDO = ["", "Undo", "Undo both"];

/** Every new time taken back: the tasks are where they were. */
function UndoAll({ tasks }: { tasks: readonly Slipped[] }) {
  const undo = useUndo();
  const [busy, setBusy] = useState(false);
  const moved = tasks.filter((task) => task.change_set_id);
  const [first] = moved;
  if (!first) return null;
  const all = async () => {
    setBusy(true);
    // Two of them may have been moved by one change
    for (const id of new Set(moved.flatMap((task) => task.change_set_id ?? [])))
      if (!(await undo(id))) break;
    setBusy(false);
  };
  return (
    <Button
      small
      action="undo"
      disabled={busy}
      aria-busy={busy}
      aria-label={moved.length === 1 ? `Undo the new time of ${first.title}` : undefined}
      onClick={() => void all()}
    >
      {UNDO[moved.length] ?? `Undo all ${String(moved.length)}`}
    </Button>
  );
}

export function SlippedList({
  tasks,
  zone,
  readOnly,
}: {
  tasks: readonly Slipped[];
  zone: string;
  readOnly: boolean;
}) {
  const finish = useFinish();
  if (!tasks.length) return <Finishing finish={finish} />;
  const title = tasks.every((task) => task.now) ? "Slipped, with a new time" : "Slipped";
  return (
    <div className="grid gap-2">
      <Section title={title}>
        {tasks.map((task) => (
          <SlippedTask
            key={task.item_id}
            task={task}
            zone={zone}
            readOnly={readOnly}
            finish={finish}
          />
        ))}
      </Section>
      <Finishing finish={finish} />
      {!readOnly && (
        <div>
          <UndoAll tasks={tasks} />
        </div>
      )}
    </div>
  );
}

const TOOK: { id: Took; label: string }[] = [
  { id: "quicker", label: "Quicker" },
  { id: "about_right", label: "About right" },
  { id: "longer", label: "Longer" },
];

function HowLong({ id, title }: { id: string; title: string }) {
  const write = useWrite();
  const say = useSay();
  const { data: item } = useQuery(itemQuery(id));
  const [chosen, setChosen] = useState<Took | null>(null);
  const last = useRef(0);
  // Opened again, it isn't done, so there is nothing to say of it
  if (item?.status !== "done") return null;
  const choose = (took: Took) => {
    const turn = (last.current += 1);
    setChosen(took);
    write((init) =>
      api.POST("/api/items/{item_id}/took", {
        params: { path: { item_id: id } },
        body: { took },
        ...init,
      }),
    )
      .catch(() => {
        say("I couldn't note that. Try again.");
      })
      .finally(() => {
        // What the item says from now on, an undo included
        if (turn === last.current) setChosen(null);
      });
  };
  return (
    <Segmented
      label={`How long it took: ${title}`}
      segments={TOOK}
      value={chosen ?? item.took}
      onChange={(took) => {
        choose(took as Took);
      }}
    />
  );
}

export function DoneToday({
  rows,
  late,
  readOnly,
}: {
  rows: readonly PartRow[];
  /** Done since the wrap came, though it slipped. */
  late: readonly Slipped[];
  readOnly: boolean;
}) {
  if (!rows.length && !late.length) return null;
  const asked = !readOnly && rows.some((row) => row.asks);
  return (
    <div className="grid gap-2">
      <Section title="Done">
        {rows.map(({ text, note, link, asks, undo }) => (
          <LinkRow
            key={link?.id ?? text}
            title={text}
            href={link ? itemAt(link.id) : undefined}
            note={note ?? undefined}
            end={
              undo && !readOnly ? (
                <UndoIt changeSetId={undo} title={text} />
              ) : (
                asks && link && !readOnly && <HowLong id={link.id} title={text} />
              )
            }
          />
        ))}
        {late.map((task) => (
          <LinkRow key={task.item_id} title={task.title} href={itemAt(task.item_id)} />
        ))}
      </Section>
      {asked && (
        <p className="small muted">How long they took helps me plan. Skip it if you like.</p>
      )}
    </div>
  );
}

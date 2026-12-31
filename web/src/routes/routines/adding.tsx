// A routine of your own (jess-automations.js, "Adding a routine"): its name, its days and time, and its parts. Try it now
// adds it and runs it once: it stays off until that worked.

import { useState } from "react";

import { Button } from "@/components/button";
import { Field } from "@/components/field";
import { Warning } from "@/components/surfaces";
import { AskBeforeLeaving } from "@/shell/ask-before-leaving";
import { moved, type OwnPart, type RoutineSpec } from "./data";
import { PartList } from "./part-list";
import { scheduleOf, type TypedTime } from "./schedule";
import { inShort, isChanged, NEW_PART, type TypedPart, typedPart } from "./typed-part";
import { TimeFields } from "./when";
import { refusal, type RoutineWrites } from "./writes";
import { WritingPart } from "./writing-part";

const NAME_LENGTH = 100;
const MOST_PARTS = 20;
const FIRST_TIME: TypedTime = { every: "day:5", days: [], at: "10:00" };

interface Drafted {
  /** On this page only: the API gives its own once it is added. */
  id: string;
  on: boolean;
  part: OwnPart;
}

/** The parts it will have, and the one being written. */
function useDraftParts() {
  const [parts, setParts] = useState<Drafted[]>([]);
  const [writing, setWriting] = useState<{ id: string; from: TypedPart; typed: TypedPart } | null>(
    null,
  );
  const close = () => {
    setWriting(null);
  };
  return {
    parts,
    setParts,
    writing,
    close,
    add: () => {
      setWriting({ id: crypto.randomUUID(), from: NEW_PART, typed: NEW_PART });
    },
    edit: (id: string) => {
      const part = parts.find((each) => each.id === id)?.part;
      if (!part) return;
      const from = typedPart(part);
      setWriting({ id, from, typed: from });
    },
    type: (typed: TypedPart) => {
      setWriting((now) => now && { ...now, typed });
    },
    save: (part: OwnPart) => {
      const id = writing?.id ?? "";
      setParts((now) =>
        now.some((each) => each.id === id)
          ? now.map((each) => (each.id === id ? { ...each, part } : each))
          : [...now, { id, on: true, part }],
      );
      close();
    },
    remove: () => {
      setParts((now) => now.filter((each) => each.id !== writing?.id));
      close();
    },
  };
}

type DraftParts = ReturnType<typeof useDraftParts>;

function DraftList({ draft }: { draft: DraftParts }) {
  const { parts, setParts, writing } = draft;
  return (
    <PartList
      parts={parts.map(({ id, on, part }) => ({
        id,
        on,
        own: true,
        name: part.name,
        note: `Yours: "${inShort(part.words)}"`,
      }))}
      onMove={(id, by) => {
        setParts((now) =>
          moved(
            now,
            now.findIndex((each) => each.id === id),
            by,
          ),
        );
      }}
      onEdit={writing ? undefined : draft.edit}
      onTurn={(id, on) => {
        setParts((now) => now.map((each) => (each.id === id ? { ...each, on } : each)));
      }}
    />
  );
}

function Parts({ draft, writes }: { draft: DraftParts; writes: RoutineWrites }) {
  const { parts, writing } = draft;
  return (
    <>
      {parts.length > 0 && <DraftList draft={draft} />}
      {writing ? (
        <WritingPart
          key={writing.id}
          typed={writing.typed}
          onType={draft.type}
          unsaved={isChanged(writing.typed, writing.from)}
          answered={false}
          writes={writes}
          onSave={draft.save}
          onLeave={draft.close}
          onRemove={parts.some(({ id }) => id === writing.id) ? draft.remove : undefined}
        />
      ) : (
        parts.length < MOST_PARTS && (
          <div>
            <Button action="add" onClick={draft.add}>
              Add a part
            </Button>
          </div>
        )
      )}
    </>
  );
}

export interface NewRoutineProps {
  writes: RoutineWrites;
  /** It is there: `routine` is what Automations knows it by. Runs it once, and opens it. */
  onAdded: (routine: string) => void;
  /** Asks first when something typed would be lost. */
  onLeave: () => void;
}

/** The routine as the API takes it, or what is missing from it. */
function drafted(name: string, time: TypedTime, parts: readonly Drafted[]): RoutineSpec | string {
  const schedule = scheduleOf(time);
  if (!name.trim()) return "Give it a name.";
  if (!schedule) return "Choose at least one day, and a time.";
  if (!parts.some(({ on }) => on)) return "Add a part first, and leave it on.";
  return {
    name: name.trim(),
    schedule,
    answered: false,
    parts: parts.map(({ on, part }) => ({ is_on: on, part })),
  };
}

/** Adding it once, and why it was refused. */
function useAdding({ writes, onAdded }: NewRoutineProps) {
  const [refused, setRefused] = useState("");
  const [busy, setBusy] = useState(false);
  const add = async (routine: RoutineSpec | string) => {
    if (busy) return;
    if (typeof routine === "string") {
      setRefused(routine);
      return;
    }
    setBusy(true);
    try {
      const { runs_as } = await writes.add(routine);
      onAdded(runs_as);
      setRefused("");
    } catch (error) {
      setBusy(false);
      setRefused(refusal(error));
    }
  };
  return { refused, busy, add };
}

export function NewRoutine(props: NewRoutineProps) {
  const [name, setName] = useState("");
  const [time, setTime] = useState(FIRST_TIME);
  const { refused, busy, add } = useAdding(props);
  const draft = useDraftParts();
  const { parts, writing } = draft;
  const typed = Boolean(name.trim()) || parts.length > 0 || time !== FIRST_TIME;
  const unsaved = typed || (writing !== null && isChanged(writing.typed, writing.from));
  return (
    <section className="card" aria-label="A routine of your own">
      <h2>A routine of your own</h2>
      <Field
        label="Name"
        placeholder="Monthly look at money"
        autoFocus
        autoComplete="off"
        maxLength={NAME_LENGTH}
        value={name}
        onChange={(event) => {
          setName(event.target.value);
        }}
      />
      <TimeFields typed={time} onType={setTime} />
      <Parts draft={draft} writes={props.writes} />
      {!writing && (
        <>
          <p className="small muted">It stays off until it ran once and you saw what it does.</p>
          {refused && <Warning>{refused}</Warning>}
          <div className="flex flex-wrap gap-2">
            <Button
              action="run"
              variant="primary"
              aria-disabled={busy || undefined}
              onClick={() => void add(drafted(name, time, parts))}
            >
              Try it now
            </Button>
            <Button action="close" onClick={props.onLeave}>
              Leave it
            </Button>
          </div>
        </>
      )}
      <AskBeforeLeaving unsaved={unsaved && !busy} />
    </section>
  );
}

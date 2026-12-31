// A routine of your own (jess-automations.js, "Adding a routine"): its name, when it starts, and its parts. Try it now
// adds it and runs it once: it stays off until that worked.

import { useState } from "react";

import { Button } from "@/components/button";
import { Field } from "@/components/field";
import { Warning } from "@/components/surfaces";
import { AskBeforeLeaving } from "@/shell/ask-before-leaving";
import type { PartSpec, RoutineSpec } from "./data";
import { Parts } from "./parts";
import { NEW_START, scheduleFrom, type TypedStart } from "./starts";
import { type ChangeParts, useWriting } from "./use-writing";
import { StartFields } from "./start-fields";
import { refusal, type RoutineWrites } from "./writes";

const NAME_LENGTH = 100;

/** The parts it will have. Each has an id on this page only: the API gives its own once it is added. */
function useDraftParts() {
  const [parts, setParts] = useState<PartSpec[]>([]);
  const changeParts: ChangeParts = (how) => {
    setParts((now) => how(now).map((part) => ({ ...part, id: part.id ?? crypto.randomUUID() })));
    return undefined;
  };
  return { parts, changeParts, writing: useWriting(parts, changeParts) };
}

export interface NewRoutineProps {
  writes: RoutineWrites;
  /** It is there: `routine` is what Automations knows it by. Runs it once, and opens it. */
  onAdded: (routine: string) => void;
  /** Asks first when something typed would be lost. */
  onLeave: () => void;
}

/** The routine as the API takes it, or what is missing from it. */
function drafted(
  name: string,
  start: TypedStart,
  parts: readonly PartSpec[],
): RoutineSpec | string {
  const schedule = scheduleFrom(start);
  if (!name.trim()) return "Give it a name.";
  if (typeof schedule === "string") return schedule;
  if (!parts.some((each) => each.is_on)) return "Add a part first, and leave it on.";
  return {
    name: name.trim(),
    schedule,
    answered: false,
    parts: parts.map(({ is_on, part }) => ({ is_on, part })),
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
  const [start, setStart] = useState(NEW_START);
  const { refused, busy, add } = useAdding(props);
  const { parts, changeParts, writing } = useDraftParts();
  const typed = Boolean(name.trim()) || parts.length > 0 || start !== NEW_START;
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
      <StartFields typed={start} onType={setStart} />
      <Parts {...{ parts, changeParts, writing, writes: props.writes }} />
      {!writing.writing && (
        <>
          <p className="small muted">It stays off until it ran once and you saw what it does.</p>
          {refused && <Warning>{refused}</Warning>}
          <div className="flex flex-wrap gap-2">
            <Button
              action="run"
              variant="primary"
              aria-disabled={busy || undefined}
              onClick={() => void add(drafted(name, start, parts))}
            >
              Try it now
            </Button>
            <Button action="close" onClick={props.onLeave}>
              Leave it
            </Button>
          </div>
        </>
      )}
      <AskBeforeLeaving unsaved={(typed || writing.unsaved) && !busy} />
    </section>
  );
}

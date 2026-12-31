// What a routine's page has of its own in Automations (jess-automations.js, "A routine" and "Writing a part"): when it
// runs, its parts, one of yours being written, and on the weekly review what you never get to.

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { Button } from "@/components/button";
import { Warning } from "@/components/surfaces";
import { AskBeforeLeaving } from "@/shell/ask-before-leaving";
import {
  builtInQuery,
  isEmpty,
  isReview,
  moved,
  type OwnPart,
  type PartSpec,
  type PartView,
  type MadeRoutine,
} from "./data";
import { NeverGotTo } from "./never";
import { type ListedPart, PartList } from "./part-list";
import { inShort, isChanged, NEW_PART, type TypedPart, typedPart } from "./typed-part";
import { WhenCard } from "./when";
import { refusal, type RoutineWrites } from "./writes";
import { WritingPart } from "./writing-part";

const MOST_PARTS = 20;

function useListed(parts: readonly PartView[]): ListedPart[] {
  const { data: builtIn = [] } = useQuery(builtInQuery);
  return parts.map(({ id, name, is_on: on, part, page_gone, part_gone }) => {
    if (part.type === "built_in") {
      const note = builtIn.find(({ kind }) => kind === part.kind)?.about ?? "";
      return { id, name, on, own: false, note };
    }
    if (part.type !== "own") {
      const kind = part.type === "script" ? "A script" : "A skill";
      return { id, name, on, own: false, note: part_gone ? `${kind} that isn't in use` : kind };
    }
    const gone = page_gone ? ". The page it is kept on is gone: pick another" : "";
    return { id, name, on, own: true, note: `Yours: "${inShort(part.words)}"${gone}` };
  });
}

/** The part being written: a new one with no id, and as it was before. */
interface Writing {
  id: string | null;
  from: TypedPart;
  typed: TypedPart;
}

type ChangeParts = (how: (parts: PartSpec[]) => PartSpec[]) => Promise<unknown>;

/** Opening, saving and leaving the part being written. */
function useWriting(
  routine: MadeRoutine,
  changeParts: ChangeParts,
  onWriting: (on: boolean) => void,
) {
  const [writing, setWriting] = useState<Writing | null>(null);
  // Once one was written, the focus goes on from the button under the parts
  const [wrote, setWrote] = useState(false);
  const write = (next: Writing | null) => {
    setWriting(next);
    setWrote(true);
    onWriting(next !== null);
  };
  const id = writing?.id ?? null;
  return {
    writing,
    wrote,
    unsaved: writing !== null && isChanged(writing.typed, writing.from),
    add: () => {
      write({ id: null, from: NEW_PART, typed: NEW_PART });
    },
    edit: (editing: string) => {
      const part = routine.parts.find((each) => each.id === editing)?.part;
      if (part?.type !== "own") return;
      const from = typedPart(part);
      write({ id: editing, from, typed: from });
    },
    type: (typed: TypedPart) => {
      setWriting((now) => now && { ...now, typed });
    },
    leave: () => {
      write(null);
    },
    save: async (part: OwnPart) => {
      await changeParts((parts) =>
        id === null || !parts.some((each) => each.id === id)
          ? [...parts, { is_on: true, part }]
          : parts.map((each) => (each.id === id ? { ...each, part } : each)),
      );
      write(null);
    },
    remove:
      id === null
        ? undefined
        : async () => {
            await changeParts((parts) => parts.filter((each) => each.id !== id));
            write(null);
          },
  };
}

/** Its parts in their order, and why a change was refused. */
function PartsInOrder({
  routine,
  changeParts,
  onEdit,
}: {
  routine: MadeRoutine;
  changeParts: ChangeParts;
  onEdit: ((id: string) => void) | undefined;
}) {
  const [refused, setRefused] = useState("");
  const press: (...args: Parameters<ChangeParts>) => void = (how) => {
    setRefused("");
    changeParts(how).catch((error: unknown) => {
      setRefused(refusal(error));
    });
  };
  return (
    <>
      <PartList
        parts={useListed(routine.parts)}
        onMove={(moving, by) => {
          press((parts) => {
            const from = parts.findIndex((part) => part.id === moving);
            const to = from + by;
            return from < 0 || to < 0 || to >= parts.length ? parts : moved(parts, from, by);
          });
        }}
        onEdit={onEdit}
        onTurn={(turning, on) => {
          press((parts) =>
            parts.map((part) => (part.id === turning ? { ...part, is_on: on } : part)),
          );
        }}
      />
      {refused && <Warning>{refused}</Warning>}
    </>
  );
}

/** Why it doesn't run. */
function NothingInIt({ routine }: { routine: MadeRoutine }) {
  const some = routine.parts.length > 0;
  return (
    <p role="status">
      {some ? "Every part is off" : "It has no part yet"}, so it doesn&apos;t run.{" "}
      {some ? "Turn one on, and it runs again." : "Add one first."}
    </p>
  );
}

interface RoutinePartsProps {
  routine: MadeRoutine;
  writes: RoutineWrites;
  /** Whether a part is being written, which nothing may take away. */
  onWriting: (on: boolean) => void;
}

export function RoutineParts({ routine, writes, onWriting }: RoutinePartsProps) {
  const changeParts: ChangeParts = (how) =>
    writes.change(routine.id, (now) => ({ ...now, parts: how(now.parts) }));
  const { writing, wrote, unsaved, ...part } = useWriting(routine, changeParts, onWriting);
  return (
    <>
      {!writing && <WhenCard routine={routine} writes={writes} />}
      <section className="sec">
        <div>
          <h2>What is in it</h2>
          <p className="muted">
            In this order. Turn off what you don&apos;t want, and add your own.
          </p>
        </div>
        {isEmpty(routine) && <NothingInIt routine={routine} />}
        <PartsInOrder
          routine={routine}
          changeParts={changeParts}
          // Another one being written is saved or left first
          onEdit={writing ? undefined : part.edit}
        />
        {writing && (
          <WritingPart
            typed={writing.typed}
            onType={part.type}
            unsaved={unsaved}
            answered={routine.answered}
            writes={writes}
            onSave={part.save}
            onLeave={part.leave}
            onRemove={part.remove}
          />
        )}
        {!writing && routine.parts.length < MOST_PARTS && (
          <div>
            <Button action="add" autoFocus={wrote} onClick={part.add}>
              Add a part
            </Button>
          </div>
        )}
      </section>
      {!writing && isReview(routine) && <NeverGotTo writes={writes} />}
      <AskBeforeLeaving unsaved={unsaved} />
    </>
  );
}

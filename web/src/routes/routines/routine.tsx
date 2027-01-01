// What a routine's page has of its own in Automations (jess-automations.js, "A routine", "Writing a part" and "A routine
// of yours"): when it runs, its parts, the one being added or changed, and on the weekly review what you never get to.

import { useEffect, useEffectEvent } from "react";

import { AskBeforeLeaving } from "@/shell/ask-before-leaving";
import { isEmpty, isReview, isShipped, type MadeRoutine } from "./data";
import { NeverGotTo } from "./never";
import { Parts } from "./parts";
import { useStart } from "./use-start";
import { type ChangeParts, useWriting } from "./use-writing";
import { WhenCard } from "./when";
import type { RoutineWrites } from "./writes";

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
  /** Whether a part is being written, or when it runs isn't saved, which nothing may take away. */
  onWriting: (on: boolean) => void;
}

export function RoutineParts({ routine, writes, onWriting }: RoutinePartsProps) {
  const changeParts: ChangeParts = (how) =>
    writes.change(routine.id, (now) => ({ ...now, parts: how(now.parts) }));
  const writing = useWriting(routine.parts, changeParts);
  const start = useStart({ routine, writes });
  const shipped = isShipped(routine);
  const free = writing.writing === null;
  const busy = !free || start.unsaved;
  const tell = useEffectEvent(onWriting);
  useEffect(() => {
    tell(busy);
  }, [busy]);
  return (
    <>
      {free && <WhenCard routine={routine} start={start} />}
      <section className="sec">
        <div>
          <h2>{shipped ? "What is in it" : "What it does"}</h2>
          <p className="muted">
            {shipped
              ? "In this order. Turn off what you don't want, and add your own."
              : "In this order. Each part gets what the ones before it found."}
          </p>
        </div>
        {isEmpty(routine) && <NothingInIt routine={routine} />}
        <Parts {...{ parts: routine.parts, changeParts, writing, writes, routine }} />
      </section>
      {free && isReview(routine) && <NeverGotTo writes={writes} />}
      <AskBeforeLeaving unsaved={writing.unsaved || start.unsaved} />
    </>
  );
}

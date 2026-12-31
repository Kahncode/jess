// When a routine starts, as it is typed on its page, and saving it. The page holds it, so that it stays while a part is
// written, and asks before losing it.

import { useState } from "react";

import type { MadeRoutine } from "./data";
import { isUnsaved, scheduleFrom, type TypedStart, typedStart } from "./starts";
import { refusal, type RoutineWrites } from "./writes";

interface StartProps {
  routine: MadeRoutine;
  writes: RoutineWrites;
  /** Once a change went through. */
  onSaved?: (() => void) | undefined;
}

export function useStart({ routine, writes, onSaved }: StartProps) {
  const held = typedStart(routine);
  const [typed, setTyped] = useState<TypedStart | null>(null);
  const [refused, setRefused] = useState("");
  const shown = typed ?? held;
  const save = async (start: TypedStart) => {
    const schedule = scheduleFrom(start);
    if (typeof schedule === "string") {
      setRefused(schedule);
      return;
    }
    setRefused("");
    // What was typed since stays
    const settle = (next: TypedStart | null) => {
      setTyped((now) => (now === start ? next : now));
    };
    try {
      await writes.change(routine.id, (now) => ({ ...now, schedule }));
      settle(null);
      onSaved?.();
    } catch (error) {
      // Saved by its press alone: shown as chosen no more, it can be pressed again
      if (start.way === "follows_hours") settle({ ...start, follows: held.follows });
      setRefused(refusal(error));
    }
  };
  return {
    shown,
    unsaved: isUnsaved(shown, held),
    refused,
    save,
    type: (next: TypedStart) => {
      setRefused("");
      setTyped(next);
      if (next.way === "follows_hours" && next.follows !== shown.follows) void save(next);
    },
  };
}

export type StartTyping = ReturnType<typeof useStart>;

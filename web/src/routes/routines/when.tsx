// When a routine runs, on its page and in the onboarding: what is chosen applies with its button, but for which of your
// hours it follows, which applies at once.

import { type SubmitEvent, useState } from "react";

import { Button } from "@/components/button";
import { Card, Warning } from "@/components/surfaces";
import { useFormat } from "@/shell/format";
import type { MadeRoutine } from "./data";
import { followsWords } from "./schedule";
import { StartFields } from "./start-fields";
import { scheduleFrom, type TypedStart, typedStart } from "./starts";
import { refusal, type RoutineWrites } from "./writes";

interface WhenProps {
  routine: MadeRoutine;
  writes: RoutineWrites;
  /** Of the card. */
  title?: string;
  /** Once a change went through. */
  onSaved?: (() => void) | undefined;
}

/** What is chosen but not saved yet, and saving it. */
function useStart({ routine, writes, onSaved }: WhenProps) {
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
    try {
      await writes.change(routine.id, (now) => ({ ...now, schedule }));
      setTyped(null);
      onSaved?.();
    } catch (error) {
      setRefused(refusal(error));
    }
  };
  return {
    shown,
    changed: JSON.stringify(shown) !== JSON.stringify(held),
    refused,
    save,
    type: (next: TypedStart) => {
      setRefused("");
      setTyped(next);
      if (next.way === "follows_hours" && next.follows !== shown.follows) void save(next);
    },
  };
}

export function WhenCard(props: WhenProps) {
  const { routine, title = "When" } = props;
  const format = useFormat();
  const { shown, changed, refused, save, type } = useStart(props);
  const follows = shown.way === "follows_hours";
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    if (!follows) void save(shown);
  };
  return (
    <Card label={title}>
      <h3>{title}</h3>
      <form className="grid gap-3" onSubmit={submit}>
        <StartFields
          typed={shown}
          onType={type}
          followed={
            routine.schedule.kind === "follows_hours" ? followsWords(format, routine) : undefined
          }
        />
        {changed && !follows && (
          <div>
            <Button type="submit" action="confirm">
              {shown.way === "at_time" ? "Save the time" : "Save what starts it"}
            </Button>
          </div>
        )}
      </form>
      {refused && <Warning>{refused}</Warning>}
    </Card>
  );
}

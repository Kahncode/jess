// When a routine runs, on its page and in the onboarding: what is chosen applies with its button, but for which of your
// hours it follows, which applies at once.

import type { SubmitEvent } from "react";

import { Button } from "@/components/button";
import { Card, Warning } from "@/components/surfaces";
import { useFormat } from "@/shell/format";
import type { MadeRoutine } from "./data";
import { followsWords } from "./schedule";
import { StartFields } from "./start-fields";
import type { StartTyping } from "./use-start";

interface WhenProps {
  routine: MadeRoutine;
  start: StartTyping;
  /** Of the card. */
  title?: string;
}

export function WhenCard({ routine, start, title = "When" }: WhenProps) {
  const format = useFormat();
  const { shown, unsaved, refused, save, type } = start;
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
        {unsaved && !follows && (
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

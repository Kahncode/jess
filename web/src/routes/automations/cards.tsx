// What opens on Automations (jess-automations.js): pausing one (skip the next one, until I resume, or until a day),
// moving its next time alone, and pausing a whole space. Each closes with Leave it; nothing happens by leaving.

import { useQuery } from "@tanstack/react-query";
import { type SubmitEvent, useState } from "react";

import { Button } from "@/components/button";
import { Segmented } from "@/components/segmented";
import { addUnits } from "@/routes/projects/repeats";
import { Field } from "@/routes/projects/page/panels";
import { useFormat } from "@/shell/format";
import { spacesQuery } from "@/shell/queries";
import { useSpace } from "@/shell/space";
import type { Automation } from "./data";
import type { AutomationWrites } from "./writes";
import { inSentence } from "./words";

interface CardProps {
  automation: Automation;
  writes: AutomationWrites;
  onClose: () => void;
}

/** A week from today, YYYY-MM-DD: the day a pause offers first. */
function useInAWeek(): string {
  const format = useFormat();
  return addUnits(format.dayKey(new Date()), 7, "days");
}

export function PauseCard({ automation, writes, onClose }: CardProps) {
  const [until, setUntil] = useState(useInAWeek());
  const pause = (day: string | null) => {
    onClose();
    void writes.pause(automation, day);
  };
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    pause(until);
  };
  return (
    <form className="card" aria-label="Pause it" onSubmit={submit}>
      <h3>Pause {inSentence(automation)}</h3>
      <div className="flex flex-wrap gap-2">
        {automation.routine && automation.next_at && (
          <Button
            action="skip"
            onClick={() => {
              onClose();
              void writes.skipNext(automation.routine ?? "");
            }}
          >
            Skip the next one
          </Button>
        )}
        <Button
          action="pause"
          onClick={() => {
            pause(null);
          }}
        >
          Until I resume
        </Button>
      </div>
      <div className="p-fields flex flex-wrap gap-2">
        <Field label="Or until" type="date" short value={until} onValue={setUntil} />
        <Button type="submit" action="pause">
          Pause until then
        </Button>
      </div>
      <p className="small muted">What it would have done meanwhile is skipped, not caught up.</p>
      <div className="flex flex-wrap gap-2">
        <Button action="close" onClick={onClose}>
          Leave it
        </Button>
      </div>
    </form>
  );
}

const pad = (n: number) => String(n).padStart(2, "0");

export function MoveCard({ automation, writes, onClose }: CardProps) {
  const format = useFormat();
  const [next] = useState(() => new Date(automation.next_at ?? Date.now()));
  const [day, setDay] = useState(format.dayKey(next));
  const [time, setTime] = useState(`${pad(next.getHours())}:${pad(next.getMinutes())}`);
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    onClose();
    // A day and time on this device, as the moment the API takes
    void writes.moveNext(automation.routine ?? "", new Date(`${day}T${time}`).toISOString());
  };
  return (
    <form className="card" aria-label="Move the next one" onSubmit={submit}>
      <h3>Move the next one</h3>
      <p className="muted">{format.when(next)}. The others keep their times.</p>
      <div className="p-fields flex flex-wrap gap-2">
        <Field label="Day" type="date" short value={day} autoFocus onValue={setDay} />
        <Field label="Time" type="time" short value={time} onValue={setTime} />
      </div>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" action="plan">
          Move it
        </Button>
        <Button action="close" onClick={onClose}>
          Leave it
        </Button>
      </div>
    </form>
  );
}

/** "Your reminders still come. Work goes on as usual." */
function stillComes(others: string[]): string {
  if (!others.length) return "Your reminders still come.";
  return `Your reminders still come. ${others.join(" and ")} ${others.length > 1 ? "go" : "goes"} on as usual.`;
}

/** Pausing everything in a space: its routines, conditions and follow-ups. Reminders you set still come. */
export function SpacePauseCard({ writes, onClose }: Omit<CardProps, "automation">) {
  const { data: spaces = [] } = useQuery(spacesQuery);
  const chosen = useSpace();
  const [picked, setPicked] = useState<string | null>(null);
  const [until, setUntil] = useState(useInAWeek());
  const space = spaces.find((s) => s.id === (picked ?? chosen)) ?? spaces[0];
  if (!space) return null;
  const others = spaces.filter((s) => s.id !== space.id).map((s) => s.name);
  const pause = (day: string | null) => {
    onClose();
    void writes.pauseSpace(space.id, day);
  };
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    pause(until);
  };
  return (
    <form className="card grow" aria-label="Pause everything in a space" onSubmit={submit}>
      <h3>Pause everything in a space</h3>
      <div className="p-fields flex flex-wrap gap-2">
        <Segmented
          label="Space"
          segments={spaces.map((s) => ({ id: s.id, label: s.name }))}
          value={space.id}
          onChange={setPicked}
        />
        <Button
          action="pause"
          onClick={() => {
            pause(null);
          }}
        >
          Until I resume
        </Button>
        <Field label="Or until" type="date" short value={until} onValue={setUntil} />
      </div>
      <p className="small muted">{stillComes(others)}</p>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" action="pause">
          Pause {space.name}
        </Button>
        <Button action="close" onClick={onClose}>
          Leave it
        </Button>
      </div>
    </form>
  );
}
